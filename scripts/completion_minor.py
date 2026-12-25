#!/usr/bin/env python3
"""Minor-scope membership and the schema-2 run record for `/implement vX.Y`.

Installed at ~/.nexus-hub/scripts/completion_minor.py beside
check_plan_completion.py, which dispatches here and stays a thin dispatcher:

    check_plan_completion.py members vX.Y        one member plan path per line, in
                                                 version order; excluded plans and
                                                 their reason on stderr
    check_plan_completion.py record render|create --minor vX.Y --session ID --approvals F
    check_plan_completion.py record answer --minor vX.Y --session ID --blocker N [--member vX.Y.Z]
    check_plan_completion.py record pause|resume --minor vX.Y --session ID
    check_plan_completion.py record add-class --minor vX.Y --session ID --class archive-member
                                                 (after record render --action add-class --class ...)
    check_plan_completion.py record path --minor vX.Y

The rules this module executes are owned by the completion contract
(catalog/skills/workflow/implement-phase/references/completion-contract.md,
"Run record" and "Minor membership"); read it before changing this file.

Every function takes the checker module as `ck` instead of importing it, so the
checker run as a script and the checker imported by a test share one module.
Output never carries free text from a plan, git, or gh: only repository-relative
plan paths, validated version tokens, and fixed reason ids.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import fnmatch
import hashlib
import hmac
import json
import os
import re
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from functools import wraps
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Callable, Iterator

import approval_binding  # installed as a sibling in ~/.nexus-hub/scripts/
import approval_page  # installed as a sibling in ~/.nexus-hub/scripts/
import completion_budget as _completion_budget

CHECK_MINOR_TOTAL_SECONDS = _completion_budget.CHECK_MINOR_TOTAL_SECONDS
check_minor_seconds = _completion_budget.check_minor_seconds

if TYPE_CHECKING:
    import check_plan_completion

    RepoContext = check_plan_completion.RepoContext

MINOR_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\Z", re.ASCII)
PLAN_VERSION_RE = re.compile(
    r"^\*\*Version\*\*:\s*v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\b", re.MULTILINE
)
ANY_VERSION_RE = re.compile(r"^\*\*Version\*\*:\s*v?\d+\.\d+\.\d+\b", re.MULTILINE)
STATUS_RE = re.compile(r"^\*\*Status\*\*:\s*`?([A-Za-z-]+)", re.MULTILINE)
SLUG_RE = re.compile(r"^\*\*Slug\*\*:\s*([A-Za-z0-9._-]+)", re.MULTILINE)
GAP_ID_RE = re.compile(r"^v\d+\.\d+(?:\.\d+)?#[A-Z]{2,4}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\Z", re.ASCII)
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+\Z", re.ASCII)
PLAN_TOKEN_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z", re.ASCII)

DONE_STATUSES = {"complete", "superseded", "shipped"}
MINOR_BUDGET_SECONDS = 60.0
EXIT_EMPTY = 1
EXIT_MINOR_MALFORMED = 3  # a duplicate version or an unreadable plan stops the run

# Canonical, legacy, and archive layouts, in that order. Membership reads each
# plan's own `**Version**` line, so a directory only narrows the search.
PLAN_GLOBS = (
    "docs/releases/v{M}/v{M}.{m}/plans/*.md",
    "docs/v{M}/v{M}.{m}/plans/*.md",
    "docs/versions/v{M}/v{M}.{m}/plans/*.md",
    "docs/v{M}.{m}/plans/*.md",
    "docs/archives/v{M}/v{M}.{m}/plans/*.md",
    "docs/archive/v{M}/v{M}.{m}/plans/*.md",
    "docs/archive/versions/v{M}/v{M}.{m}/plans/*.md",
)


class ObservationUnavailable(Exception):
    """A required observation did not run; no negative fact was established."""


class MinorMalformed(Exception):
    """A minor whose plans cannot be ordered: exit 3 with `MALFORMED: ...`."""


@dataclass
class Plan:
    rel: str
    version: str
    order: tuple[int, int, int]
    status: str
    slug: str
    text: str


@dataclass
class Membership:
    members: list[Plan] = field(default_factory=list)
    excluded: list[tuple[Plan, str]] = field(default_factory=list)

    def undecidable(self) -> list[Plan]:
        return [p for p, reason in self.excluded if reason in ("cannot-verify-shipped", "cannot-verify-owned")]


@dataclass
class MinorState:
    record: dict | None = None
    forced: tuple[str, int] | None = None
    notices: list[str] = field(default_factory=list)
    # A verified record bound to another session: only a resume paste may adopt it.
    other_session: dict | None = None


# --------------------------------------------------------------------------- parsing


def parse_minor(ck: ModuleType, token: str) -> tuple[int, int]:
    """(major, minor) for `vMAJOR.MINOR`; anything else is usage, never a run."""
    match = MINOR_RE.match(token or "")
    if not match:
        raise ck.Malformed(f"not a minor scope token (expected vMAJOR.MINOR such as v0.5): {token!r}")
    return int(match.group(1)), int(match.group(2))


def scan_plans(root: Path, major: int, minor: int, *, strict: bool = True) -> list[Plan]:
    """Every plan of the minor across all layouts, deduplicated by path.

    Raises MinorMalformed for an unreadable plan or, when `strict`, two plans with
    one version. The gap scope reads historical minors plan by plan, where a
    duplicate version does not change which plans a live run owns (`strict=False`).
    """
    seen: dict[str, Path] = {}
    for pattern in PLAN_GLOBS:
        for path in sorted(root.glob(pattern.format(M=major, m=minor))):
            seen.setdefault(path.resolve().as_posix(), path)
    plans: list[Plan] = []
    for path in seen.values():
        rel = path.resolve().relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise MinorMalformed(f"plan unreadable {rel}") from exc
        found = PLAN_VERSION_RE.search(text)
        if not found:
            if ANY_VERSION_RE.search(text):
                # `v0.05.2` would order and key like v0.5.2 while reading as another plan.
                raise MinorMalformed(f"non-canonical version in {rel}")
            continue
        order = (int(found.group(1)), int(found.group(2)), int(found.group(3)))
        if order[:2] != (major, minor):
            continue
        status = STATUS_RE.search(text)
        slug = SLUG_RE.search(text)
        plans.append(
            Plan(
                rel=rel,
                version="v{}.{}.{}".format(*order),
                order=order,
                status=(status.group(1).lower() if status else ""),
                slug=(slug.group(1) if slug else path.stem),
                text=text,
            )
        )
    versions: dict[str, str] = {}
    for plan in sorted(plans, key=lambda p: (p.order, p.rel)):
        if plan.version in versions and strict:
            raise MinorMalformed(f"duplicate version {plan.version}")
        versions[plan.version] = plan.rel
    return sorted(plans, key=lambda p: p.order)


# --------------------------------------------------------------------------- repository state


def repo_context(ck: ModuleType, args: argparse.Namespace) -> RepoContext:
    return ck.RepoContext(Path(getattr(args, "repo", ".") or ".").resolve(), ck.Budget(MINOR_BUDGET_SECONDS))


def hosting_repo(ck: ModuleType, rctx: RepoContext, frozen: str | None = None) -> str:
    """The owner/repo hosting calls are pinned to.

    A frozen record repository first, else `repo_host.resolve_repo` (the verified
    origin URL cross-checked with `gh`), else the verified push URL's repository,
    which is the destination the approval names.
    """
    repo, _reason = ck.repo_host.resolve_repo(
        rctx.root, record_repo=frozen, git=rctx.git, gh=rctx.gh or "", run=rctx.run
    )
    return repo or rctx.url_repo(rctx.push_remote_url) or ""


def shipped(ck: ModuleType, rctx: RepoContext, repo: str, tag: str) -> str:
    """`met` when the tag is local and remote AND its Release is published.

    `unmet` when either is definitely absent; `cannot-verify` otherwise, which keeps
    the plan out of the members and stops the run rather than rebuilding a release.
    """
    tag_status = ck._tag_status(rctx, tag)
    if tag_status != "met":
        return tag_status if tag_status == "cannot-verify" else "unmet"
    return ck._release_status(rctx, repo, tag)


@dataclass
class Heads:
    """Every `feat/*` tip the ownership rule reads, and whether origin answered."""

    refs: dict[str, str] = field(default_factory=dict)
    remote_ok: bool = True


def _feat_heads(ck: ModuleType, rctx: RepoContext) -> Heads:
    """Local branches, local remote-tracking refs, and origin's live heads under `feat/`.

    Remote names carry an `origin:` prefix. When `ls-remote` fails, `remote_ok` is
    False: the remote-tracking refs still count, but a plan no other rule owns is
    then undecidable rather than assumed free.
    """
    heads = Heads()
    rc, out = rctx.run(
        [rctx.git, "-C", str(rctx.root), "for-each-ref", "--format=%(objectname) %(refname)",
         "refs/heads/feat/", "refs/remotes/origin/feat/"]
    )
    for line in out.splitlines() if rc == 0 else []:
        sha, _, ref = line.partition(" ")
        if ref.startswith("refs/remotes/origin/"):
            heads.refs["origin:" + ref.removeprefix("refs/remotes/origin/")] = sha
        else:
            heads.refs[ref.removeprefix("refs/heads/")] = sha
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-remote", "--heads", "origin"])
    if rc != 0:
        heads.remote_ok = False
        return heads
    for line in out.splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith("refs/heads/feat/"):
            # The live remote tip wins over a stale remote-tracking ref for the same branch.
            heads.refs["origin:" + ref.removeprefix("refs/heads/")] = sha
    return heads


def _integration_ref(rctx: RepoContext, branch: str) -> str | None:
    for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
        rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "rev-parse", "--verify", "-q", ref])
        if rc == 0:
            return ref
    return None


def _merged(rctx: RepoContext, sha: str, integration: str | None) -> bool:
    if integration is None:
        return False  # nothing to compare against: treat the branch as live work
    rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "merge-base", "--is-ancestor", sha, integration])
    return rc == 0


def plan_records(ck: ModuleType, rctx: RepoContext, rel: str) -> list[Path]:
    """Both key paths of a plan's record (for their locks) plus every record found by content."""
    paths = list(ck.plan_record_paths(rctx.root, rctx.key_repo, rctx.remote_url, rel))
    for path in ck.plan_record_files(rctx.root, rctx.key_repo, rctx.remote_url, rel):
        if path not in paths:
            paths.append(path)
    return paths


def _minor_record_live(ck: ModuleType, record: dict) -> bool:
    """Live until MINOR COMPLETE stamps it `completed`; there is no expiry."""
    return not record.get("completed")


def other_minor_owns(ck: ModuleType, rctx: RepoContext, version: str, own: Path | None, *, discovery=None) -> bool:
    """Another live minor record, anywhere in the runs directory, lists this version."""
    def lists(record: dict) -> bool:
        members = effective_members(ck, record) if isinstance(effective_members(ck, record), list) else []
        return record.get("schema") == ck.SCHEMA_MINOR and any(
            isinstance(m, dict) and m.get("version") == version for m in members
        )

    for path in (authority_records(ck, rctx, lists) if discovery is None else authority_records(ck, rctx, lists, discovery=discovery)):
        if own is not None and path.resolve() == own.resolve():
            continue
        record = discovery[1](path) if discovery is not None else ck.read_record(rctx, path)
        if record is None or _minor_record_live(ck, record):
            return True
    return False


def ownership(
    ck: ModuleType,
    rctx: RepoContext,
    plan: Plan,
    heads: Heads,
    integration: str | None,
    ours: set[str],
    own: Path | None = None,
    *, discovery=None,
) -> str | None:
    """`owned-by-another-run`, `cannot-verify-owned`, or None when the plan is free.

    Owned: a live per-plan record (at either key or found by content) or runner lock,
    another live minor record listing the version, or an unmerged `feat/<version>-*`
    branch (local, remote-tracking, or live on origin) that is not ours. When origin
    could not be asked, a plan none of these owns is undecidable.
    """
    for path in plan_records(ck, rctx, plan.rel):
        if ck.lock_live(path):
            return "owned-by-another-run"
        if path.is_file() and ck.record_live(rctx, path)[0]:
            return "owned-by-another-run"
    if (other_minor_owns(ck, rctx, plan.version, own) if discovery is None else other_minor_owns(ck, rctx, plan.version, own, discovery=discovery)):
        return "owned-by-another-run"
    prefix = f"feat/{plan.version}-"
    for name, sha in heads.refs.items():
        branch = name.removeprefix("origin:")
        if branch.startswith(prefix) and branch not in ours and not _merged(rctx, sha, integration):
            return "owned-by-another-run"
    return None if heads.remote_ok else "cannot-verify-owned"


def resolve_members(
    ck: ModuleType,
    rctx: RepoContext,
    token: str,
    *,
    integration_branch: str = "develop",
    frozen_repo: str | None = None,
    ours: set[str] | None = None,
    own: Path | None = None,
) -> Membership:
    """Apply the membership predicate to every plan of the minor, in version order."""
    major, minor = parse_minor(ck, token)
    plans = scan_plans(rctx.root, major, minor)
    result = Membership()
    repo = ""
    heads: Heads | None = None
    integration: str | None = None
    for plan in plans:
        if plan.status in DONE_STATUSES:
            result.excluded.append((plan, f"status-{plan.status}"))
            continue
        if not repo:
            repo = hosting_repo(ck, rctx, frozen_repo)
        state = shipped(ck, rctx, repo, plan.version)
        if state == "met":
            result.excluded.append((plan, "shipped"))
            continue
        if state == "cannot-verify":
            result.excluded.append((plan, "cannot-verify-shipped"))
            continue
        if heads is None:
            heads = _feat_heads(ck, rctx)
            integration = _integration_ref(rctx, integration_branch)
        reason = ownership(ck, rctx, plan, heads, integration, ours or set(), own)
        if reason:
            result.excluded.append((plan, reason))
            continue
        result.members.append(plan)
    return result


# --------------------------------------------------------------------------- approvals and page


def minor_spec(ck: ModuleType, path: str) -> dict:
    """The approvals file for a minor run, validated.

    Per-plan classes apply to every member; `cleanup-merged`, `gap-migration`
    (bound: the frozen list of migratable gap ids), `archive-minor`, and
    `minor-close-pr` are minor-level. `defer-gaps` is refused: in a minor run a gap
    is fixed or migrated. `members` may override one member's branch, tag, or cleanup.
    """
    spec = ck._approvals_from_file(path, minor=True)
    for entry in spec["classes"]:
        name = entry.get("class")
        if name == "defer-gaps":
            raise ck.Malformed("defer-gaps is not available in a minor run: a gap is fixed or migrated")
        if name == "gap-migration":
            ids = entry.get("bound")
            if not isinstance(ids, list) or not all(isinstance(i, str) and GAP_ID_RE.match(i) for i in ids):
                raise ck.Malformed("gap-migration bound must list gap ids such as v0.5#WN-3")
            # A security or high-severity gap migrates only when it is also named here,
            # so the page shows it on its own line rather than inside the frozen list.
            named = entry.get("named", [])
            if not isinstance(named, list) or not set(named) <= set(ids):
                raise ck.Malformed("gap-migration named must list ids that are also in bound")
    # Definition of Done 2: a minor completes only after the final cleanup pass, the
    # merged closing pull request, and the archive, so a minor run cannot be approved
    # without the three classes that authorize them.
    present = {entry.get("class") for entry in spec["classes"]}
    missing = [name for name in REQUIRED_MINOR_CLASSES if name not in present]
    if missing:
        raise ck.Malformed(
            "a minor run needs the " + ", ".join(missing) + " approval(s): it completes only after "
            "the final cleanup, the merged closing pull request, and the archive"
        )
    overrides = spec.get("members") or {}
    if not isinstance(overrides, dict):
        raise ck.Malformed("members must map a version to its overrides")
    for version, entry in overrides.items():
        if not isinstance(entry, dict):
            raise ck.Malformed(f"members.{version} must be an object")
        for key in ("source_branch", "target_branch", "tag"):
            if key in entry and not BRANCH_RE.match(str(entry[key])):
                raise ck.Malformed(f"members.{version}.{key} is not a valid ref name")
    target = spec.get("target_branch") or "develop"
    if not BRANCH_RE.match(str(target)):
        raise ck.Malformed("target_branch is not a valid ref name")
    return spec


# The closing classes every minor run needs (Definition of Done 2).
REQUIRED_MINOR_CLASSES = ("cleanup-merged", "archive-minor", "minor-close-pr")


# Run-wide classes: copying `spend` into each member would multiply its cap by the
# member count, and the unattended bypass is one decision for the whole run.
RUN_WIDE_CLASSES = {"spend", "unattended-with-bypass"}


def _split_classes(ck: ModuleType, spec: dict) -> tuple[list[dict], list[dict]]:
    minor_level = {"cleanup-merged", *ck.MINOR_ONLY_CLASSES, *RUN_WIDE_CLASSES}
    plan_classes = [c for c in spec["classes"] if c.get("class") not in minor_level]
    minor_classes = [c for c in spec["classes"] if c.get("class") in minor_level]
    return plan_classes, minor_classes


def member_entry(ck: ModuleType, spec: dict, plan: Plan) -> dict:
    over = (spec.get("members") or {}).get(plan.version) or {}
    plan_classes, _ = _split_classes(ck, spec)
    classes = [
        # A per-plan `release` approval is bound to that member's own version.
        {**c, "bound": plan.version} if c.get("class") == "release" else dict(c)
        for c in plan_classes
    ]
    return {
        "version": plan.version,
        "plan_path": plan.rel,
        "plan_sha256": ck.plan_hash_text(plan.text),
        "source_branch": over.get("source_branch") or f"feat/{plan.version}-{plan.slug}",
        "target_branch": over.get("target_branch") or spec.get("target_branch") or "develop",
        "release_version": plan.version,
        "tag": over.get("tag") or plan.version,
        "approvals": {
            "classes": classes,
            "cleanup": over.get("cleanup") or {"branches": [], "worktrees": []},
        },
    }


def create_page(ck: ModuleType, rctx: RepoContext, token: str, spec: dict, membership: Membership, repo: str) -> dict:
    """The canonical data the minor approval page shows; the code is derived from it."""
    try:
        ck._validate_policy_paths(rctx.root, spec.get('autonomy') or {})
    except ValueError as exc:
        raise ck.Malformed(str(exc)) from exc
    members = [member_entry(ck, spec, plan) for plan in membership.members]
    _, minor_classes = _split_classes(ck, spec)
    names = {c.get("class") for c in minor_classes}
    migratable = next((c.get("bound") for c in minor_classes if c.get("class") == "gap-migration"), []) or []
    check_migratable(ck, rctx.root, minor_classes)
    return {
        'autonomy': approval_binding.validate_policy(spec['autonomy']) if spec.get('autonomy') else None,
        "action": "create",
        "scope": {"kind": "minor", "minor": token},
        "members": [
            {k: m[k] for k in ("version", "plan_path", "plan_sha256", "source_branch", "target_branch", "tag")}
            for m in members
        ],
        "excluded": [{"version": p.version, "plan": p.rel, "reason": r} for p, r in membership.excluded],
        "repo": repo,
        "head": rctx._git_out("rev-parse", "HEAD"),
        "branches": {"target": spec.get("target_branch") or "develop"},
        "releases": [{"version": m["release_version"], "tag": m["tag"]} for m in members],
        "cleanup": {
            # Today's estimate from `cleanup_merged.py --dry-run` is shown beside the page, never
            # hashed into it: the approval covers the rule, not a frozen list, and a hashed live
            # estimate would refuse the paste whenever one item changed state (Phase 6 renders it).
            "rule": "merged-and-idle" if "cleanup-merged" in names else "run-owned",
            "estimate": {m["version"]: m["approvals"]["cleanup"] for m in members},
        },
        "migratable_gaps": sorted(migratable),
        "spend_caps": spec.get("spend_caps") or {},
        "classes": [
            {"class": c.get("class"), "bound": c.get("bound"), **({"named": c["named"]} if "named" in c else {})}
            for c in spec["classes"]
        ],
    }


def check_migratable(ck: ModuleType, root: Path, minor_classes: list[dict]) -> None:
    """Refuse a page whose frozen `gap-migration` list the ledgers do not support.

    A listed id that a ledger holds must be one open, unambiguous gap there, and a
    listed id that is security or high-severity must also be in `named`, so the page
    shows it on its own line. An id no ledger holds yet is allowed: it can never
    migrate, because `migration_gate` requires it open at the record's start. The
    same page is rendered and consumed, so this holds for `record render` and
    `record create` alike.
    """
    entry = next((c for c in minor_classes if c.get("class") == "gap-migration"), None)
    if entry is None:
        return
    named = {normalize_gap_id(str(i)) for i in entry.get("named") or []}
    ledgers, _unreadable = load_ledgers(root)
    for raw in entry.get("bound") or []:
        pid = normalize_gap_id(str(raw))
        if pid is None:
            raise ck.Malformed(f"gap-migration bound lists {raw!r}, which is not a gap id")
        token, gid = pid.split("#")
        held = [i for l in ledgers if l.minor == minor_of(token) for i in l.items if i.gid == gid]
        if not held:
            continue
        found = [i for i in held if i.state == "open"]
        if len(found) != 1:
            state = "ambiguous" if found else "not an open gap"
            raise ck.Malformed(f"gap-migration bound lists {pid}, which is {state} in its ledger")
        if any(i.sensitive() for i in held) and pid not in named:
            raise ck.Malformed(
                f"gap-migration bound lists {pid}, a security or high-severity gap; list it in named too"
            )


_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
_GOAL_RE = re.compile(r"^\*\*Goal\*\*:\s*(.+?)\s*$", re.MULTILINE)
DISPLAY_GAPS = 50
DISPLAY_PHASES = 40
_PHASE_RE = re.compile(r"^## Phase (\d+):", re.MULTILINE)
_TIER_RE = re.compile(r"^\*\*Recommended model tier\*\*:\s*`?([a-z]+)`?", re.MULTILINE)
_EFFORT_RE = re.compile(r"^\*\*Recommended effort level\*\*:\s*`?([a-z]+)`?", re.MULTILINE)
_OPEN_TASK_RE = re.compile(r"^- \[ \] T\d{3,}\b", re.MULTILINE)
_SUMMARY_VERSION_RE = re.compile(r"^v\d+\.\d+\.\d+\Z", re.ASCII)
_SUMMARY_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}\Z", re.ASCII)


def plan_phases(version: str, text: str) -> list[dict]:
    """Each `## Phase N:` section's recommended tier and effort and its open task count.

    The values are raw tokens; the page renders only those that match its fixed
    tier and effort lists, so no other plan text reaches the summary.
    """
    found = list(_PHASE_RE.finditer(text))
    phases = []
    for index, match in enumerate(found):
        end = found[index + 1].start() if index + 1 < len(found) else len(text)
        body = text[match.end():end]
        tier, effort = _TIER_RE.search(body), _EFFORT_RE.search(body)
        phases.append({
            "version": version,
            "phase": int(match.group(1)),
            "tier": tier.group(1) if tier else "",
            "effort": effort.group(1) if effort else "",
            "tasks": len(_OPEN_TASK_RE.findall(body)),
        })
    return phases


def summary_input(ck: ModuleType, root: Path, path: str | None) -> dict:
    """The agent's `--summary` file: plain outcome bullets and the parallel-plan check.

    `{"outcomes": [str, ...], "parallel": {"checked": bool, "plans": [{"version",
    "slug"}]}}`. The page validates every outcome before showing it; here each named
    parallel plan must exist as a plan file, so the page never names a plan that is
    not there. No file means the summary says the parallel check was not run.
    """
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ck.Malformed(f"--summary is not a readable JSON file: {exc}") from None
    if not isinstance(data, dict) or not set(data) <= {"outcomes", "parallel"}:
        raise ck.Malformed("--summary holds only outcomes and parallel")
    parallel = data.get("parallel") or {"checked": False, "plans": []}
    plans = parallel.get("plans") if isinstance(parallel, dict) else None
    if not isinstance(plans, list) or not isinstance(parallel.get("checked"), bool):
        raise ck.Malformed("--summary parallel needs checked (true or false) and a plans list")
    for entry in plans:
        version = str((entry or {}).get("version", "")) if isinstance(entry, dict) else ""
        slug = str(entry.get("slug", "")) if isinstance(entry, dict) else ""
        if not _SUMMARY_VERSION_RE.match(version) or not _SUMMARY_SLUG_RE.match(slug):
            raise ck.Malformed("--summary parallel plans need a vX.Y.Z version and a plain slug")
        if not any((root / "docs").glob(f"**/plans/{version}-{slug}.md")):
            raise ck.Malformed(f"--summary names {version}-{slug}, which is not a plan file")
    return {"outcomes": data.get("outcomes") or [], "parallel": {"checked": parallel["checked"], "plans": plans}}


def page_display(
    root: Path, scope: str, plans: list[tuple[str, str, str]], *, earlier: bool, summary: dict | None = None
) -> dict:
    """What the approval page shows beside the hashed page, never bound by the code.

    `plans` is (version, repository-relative path, plan text) per member. Gap counts
    are the open items in each ledger at `scope`'s minor and, when `earlier`, every
    earlier minor too (a minor run's gap scope). Titles and goals are raw text: the
    page renders them only as quoted data in its details list.
    """
    shown, phases = [], []
    for version, rel, text in plans:
        phases += plan_phases(version, text)
        title = _TITLE_RE.search(text)
        goal = _GOAL_RE.search(text)
        shown.append({"version": version, "path": rel, "title": title.group(1) if title else "",
                      "goal": goal.group(1) if goal else ""})
    major, minor = minor_of(scope)
    try:
        ledgers, unreadable = load_ledgers(root)
    except OSError:
        ledgers, unreadable = [], ["?"]
    counts: dict[str, int] = {}
    gaps: list[dict] = []
    for ledger in ledgers:
        if ledger.minor > (major, minor) or (not earlier and ledger.minor != (major, minor)):
            continue
        open_items = [i for i in ledger.items if i.state == "open"]
        if open_items:
            counts[ledger.token()] = counts.get(ledger.token(), 0) + len(open_items)
        gaps += [{"id": f"{ledger.token()}#{i.gid}", "title": i.title.lstrip(":").strip()} for i in open_items]
    return {
        "plans": shown,
        "gap_counts": counts,
        "gaps": gaps[:DISPLAY_GAPS],
        "gaps_unreadable": bool(unreadable) or any(l.problems for l in ledgers),
        "phases": phases[:DISPLAY_PHASES],
        **(summary or {}),
    }


def action_page(token: str, action: str, record_nonce: str) -> dict:
    return {"action": action, "scope": {"kind": "minor", "minor": token}, "record_nonce": record_nonce}


def answer_page(ck: ModuleType, token: str, record: dict, index: int | None, member: str | None,
                rctx: RepoContext | None = None, conditional_file: str | None = None) -> dict:
    """Bind one open blocker and its actual member to the existing answer round."""
    blockers = record.get("blockers") or []
    if not isinstance(blockers, list) or not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(blockers):
        raise ck.Malformed("no open blocker at that index")
    entry = blockers[index]
    if not isinstance(entry, dict) or not entry.get("open"):
        raise ck.Malformed("no open blocker at that index")
    versions = {m.get("version") for m in effective_members(ck, record)}
    version = entry.get("version")
    if version is not None and (not isinstance(version, str) or version not in versions):
        raise ck.Malformed("blocker names a member outside this minor")
    if member is not None and (member not in versions or member != version):
        raise ck.Malformed("--member does not match this blocker's member")
    category = entry.get("category")
    if category not in ck.BLOCKER_CATEGORIES:
        raise ck.Malformed("unknown blocker category")
    page = action_page(token, "answer", str(record.get("nonce", "")))
    page["blocker"] = {"index": index, "category": category, "version": version,
                       "fingerprint": approval_binding.blocker_fingerprint(entry), "request": entry.get("request") or {},
                       "purpose": entry.get("purpose"), "why": entry.get("why")}
    if entry.get("approval_class") == "conditional-outcome" or conditional_file:
        if rctx is None or version is None:
            raise ck.Malformed("conditional disposition requires its verified member context")
        own = next(m for m in record["members"] if m["version"] == version)
        if (own.get("approvals") or {}).get("conditional_outcome") is not None:
            raise ck.Malformed("member already has a captured conditional disposition")
        ctx = ck.Context(str(rctx.root / own["plan_path"]), rctx.budget)
        try:
            proposal = json.loads(Path(conditional_file).read_text(encoding="utf-8")) if conditional_file else None
        except (OSError, ValueError) as exc:
            raise ck.Malformed("conditional disposition file cannot be read") from exc
        if conditional_file and not isinstance(proposal, dict):
            raise ck.Malformed("conditional disposition must be a JSON object")
        page["conditional_outcome"] = ck.conditional_answer_page(ctx, ck.project(record, version), entry, proposal)
    return page


# --------------------------------------------------------------------------- record



# Operational handoff reuses the original signed minor record and conditional binding.
def _controller_metadata(ck: ModuleType, record: dict, path: Path) -> dict:
    """Authenticate immutable controller metadata before any Git ownership probe."""
    key = ck._secret(create=False)
    if (key is None or record.get('schema') != ck.SCHEMA_MINOR or record.get('scope') != 'minor'
            or not hmac.compare_digest(str(record.get('approvals_hmac', '')), _sign(ck, record, key))):
        raise ck.MinorConflict('record-tampered')
    token = record.get('minor')
    parse_minor(ck, token)
    binding = record.get('implementation_controller')
    if binding is None:
        origin = str(record.get('repo_root', ''))
        current, generation = origin, 0
        common = None  # Authenticate origin/key before probing legacy Git ownership.
    elif isinstance(binding, dict):
        current = binding.get('repo_root')
        common = binding.get('git_common_dir')
        generation = binding.get('generation', 0)
        origin = binding.get('origin_root', current)
        legacy_fields = {'repo_root', 'git_common_dir'}
        transferred_fields = legacy_fields | {'origin_root', 'origin_record_key', 'generation', 'previous_root', 'head', 'at'}
        if set(binding) != (transferred_fields if generation else legacy_fields):
            raise ck.MinorConflict('invalid-controller-binding-fields')
        if (type(generation) is not int or generation < 0
                or (generation and (not isinstance(binding.get('previous_root'), str)
                                    or not re.fullmatch(r'[0-9a-f]{40}', str(binding.get('head', '')))
                                    or not isinstance(binding.get('at'), str)))):
            raise ck.MinorConflict('invalid-controller-binding')
    else:
        raise ck.MinorConflict('invalid-controller-binding')
    if not all(isinstance(value, str) and value and Path(value).is_absolute()
               and str(Path(value).resolve()) == value for value in (origin, current)):
        raise ck.MinorConflict('noncanonical-controller-binding')
    original_key = ck.record_key(Path(origin), str(record.get('repo', '')).lower(), 'minor:' + token)
    if (path.stem != original_key or record.get('repo_root') != origin
            or record.get('worktree') != origin
            or (generation and binding.get('origin_record_key') != original_key)):
        raise ck.MinorConflict('controller-origin-or-common-dir-mismatch')
    if common is not None and (not isinstance(common, str) or not common or not Path(common).is_absolute()
                               or str(Path(common).resolve()) != common):
        raise ck.MinorConflict('controller-ownership-unavailable')
    return {'origin_root': origin, 'repo_root': current, 'generation': generation,
            'git_common_dir': common, 'origin_record_key': original_key}


def controller_identity(ck: ModuleType, rctx: RepoContext, record: dict, path: Path, *, same_common: bool = True) -> dict:
    identity = _controller_metadata(ck, record, path)
    common = identity['git_common_dir']
    if common is None:
        # A failed observation raises; a verified unavailable origin stays a conflict.
        common = _common_dir(rctx, Path(identity['origin_root']))
        if not common:
            raise ck.MinorConflict('controller-ownership-unavailable')
    if same_common and common != _common_dir(rctx, rctx.root):
        raise ck.MinorConflict('controller-origin-or-common-dir-mismatch')
    return {**identity, 'git_common_dir': common}


def require_controller(ck: ModuleType, rctx: RepoContext, record: dict, path: Path) -> dict:
    identity = controller_identity(ck, rctx, record, path)
    if identity['repo_root'] != str(rctx.root):
        raise ck.MinorConflict('controller-mismatch')
    return identity


def _retired_controller_ok(ck: ModuleType, rctx: RepoContext, record: dict, path: Path) -> bool:
    """A completed record whose controller worktree no longer exists verifies from any
    checkout that shares the recorded git directory (BG-14)."""
    if not record.get("completed"):
        return False
    try:
        identity = controller_identity(ck, rctx, record, path)
    except ck.MinorConflict:
        return False
    return not Path(identity["repo_root"]).exists()


def _controller_refusal(ck: ModuleType, rctx: RepoContext, record: dict, path: Path) -> str | None:
    """`controller-mismatch (<expected worktree>)` when the signature verifies but this
    checkout is not the record's controller; None otherwise (BG-14)."""
    try:
        require_controller(ck, rctx, record, path)
    except ck.MinorConflict as exc:
        if str(exc) != "controller-mismatch":
            return None
        try:
            return f"controller-mismatch ({controller_identity(ck, rctx, record, path)['repo_root']})"
        except ck.MinorConflict:
            return None
    except ObservationUnavailable:
        return None
    return None


def minor_candidates(ck: ModuleType, rctx: RepoContext, token: str | None = None,
                     *, include_linked: bool = False, predicate=None, discovery=None) -> list[Path]:
    """Authenticated common-directory ownership includes the legacy absent-binding form."""
    batch_reader = getattr(ck, 'record_read_batch', None)
    if not callable(batch_reader):
        if getattr(ck, 'MINOR_AMENDMENT_PROTOCOL', None) != MINOR_AMENDMENT_PROTOCOL:
            raise ck.MinorConflict('minor-amendment-consumer-incompatible')
        raise ObservationUnavailable('record.provenance')
    found = []
    direct = rctx.scoped_record_path('minor:' + token) if token else None
    common = discovery[2] if discovery is not None else _common_dir(rctx, rctx.root)
    if not common:
        raise ck.MinorConflict('controller-ownership-unavailable')
    try:
        if discovery is None:
            store = ck._runs_dir()
            try:
                store.stat()
            except FileNotFoundError:
                return []
            paths = sorted(path for path in store.iterdir() if path.name.endswith('.json'))
        else:
            paths = discovery[0]
        with (nullcontext(discovery[1]) if discovery is not None else batch_reader(rctx, paths)) as read:
            for path in paths:
                if path.name.endswith('.gate.json'):
                    continue
                record = read(path)
                if record is None:
                    # No absent-create decision may hide an unreadable possible owner.
                    if include_linked or token is None or path == direct:
                        raise ck.MinorConflict('controller-ownership-unavailable')
                    continue
                if record.get('schema') != ck.SCHEMA_MINOR:
                    continue
                if token and record.get('minor') != token:
                    continue
                if predicate is not None and not predicate(record):
                    _controller_metadata(ck, record, path)
                    continue
                identity = controller_identity(ck, rctx, record, path, same_common=False)
                if identity['git_common_dir'] != common:
                    continue
                if token and not include_linked and str(rctx.root) not in {
                        identity['origin_root'], identity['repo_root']} and path != direct:
                    continue
                found.append(path)
    except OSError as exc:
        raise ck.MinorConflict('controller-ownership-unavailable') from exc
    return found


def authority_records(ck: ModuleType, rctx: RepoContext, predicate, *, discovery=None) -> list[Path]:
    paths = ck.find_records_by_content(rctx.root, predicate)
    for path in (minor_candidates(ck, rctx, predicate=predicate) if discovery is None else minor_candidates(ck, rctx, predicate=predicate, discovery=discovery)):
        record = discovery[1](path) if discovery is not None else ck.read_record(rctx, path)
        if predicate(record) and path not in paths:
            paths.append(path)
    return paths


def minor_creator(function):
    """Common/scope discovery and absent creation are one serialized operation."""
    @wraps(function)
    def wrapped(ck, args):
        ctx = repo_context(ck, args)
        try:
            with ck.minor_creation_lease(ctx, args.minor):
                owners = minor_candidates(ck, ctx, args.minor, include_linked=True)
                if len(owners) > 1:
                    raise ck.MinorConflict('multiple-minor-authorities')
                if owners:
                    raise ck.MinorConflict('minor-authority-already-exists')
                path = ctx.scoped_record_path('minor:' + args.minor)
                with ck.minor_lease(path, None, ctx):
                    return function(ck, args)
        except OSError as exc:
            raise ck.MinorConflict('controller-ownership-unavailable') from exc
    return wrapped


def minor_writer(function):
    """Acquire the shared lease before native minor command side effects."""
    @wraps(function)
    def wrapped(ck, args, *extra):
        ctx = repo_context(ck, args)
        path = record_file(ck, ctx, args.minor)
        raw = path.read_bytes() if path.exists() else None
        expected = hashlib.sha256(raw).hexdigest() if raw is not None else None
        with ck.minor_lease(path, expected, ctx):
            return function(ck, args, *extra)
    return wrapped


def _handoff_target(ck: ModuleType, source: RepoContext, record: dict, target: Path, head: str) -> RepoContext:
    raw = target
    try:
        target = target.resolve(strict=True)
    except OSError as exc:
        raise ck.MinorConflict('target-unavailable') from exc
    if not raw.is_absolute() or str(raw) != str(target):
        raise ck.MinorConflict('noncanonical-controller-target')
    listing = source._git_out('worktree', 'list', '--porcelain')
    registered = {str(Path(line[9:]).resolve()) for line in listing.splitlines() if line.startswith('worktree ')}
    if str(target) not in registered or target == source.root:
        raise ck.MinorConflict('target-not-distinct-registered-worktree')
    ctx = ck.RepoContext(target, source.budget)
    if _common_dir(ctx, target) != _common_dir(source, source.root):
        raise ck.MinorConflict('target-common-directory-mismatch')
    forbidden = {str(Path(record['repo_root']).resolve())}
    branches = set()
    for member in effective_members(ck, record):
        cleanup = member.get('approvals', {}).get('cleanup') or {}
        forbidden.update(str(Path(path).resolve()) for path in cleanup.get('worktrees', []))
        branches.update(cleanup.get('branches') or [member['source_branch']])
        implementation = member.get('implementation') or {}
        if implementation.get('worktree'):
            forbidden.add(str(Path(implementation['worktree']).resolve()))
    for block in listing.split('\n\n'):
        rows = block.splitlines()
        branch = next((line[18:] for line in rows if line.startswith('branch refs/heads/')), '')
        root = next((line[9:] for line in rows if line.startswith('worktree ')), '')
        if branch in branches and root:
            forbidden.add(str(Path(root).resolve()))
    if any(target == Path(path) or target.is_relative_to(Path(path)) for path in forbidden):
        raise ck.MinorConflict('target-is-frozen-cleanup-or-worker-path')
    rc, status = ctx.run([ctx.git, '-C', str(target), 'status', '--porcelain=v1', '--untracked-files=all'])
    flags_rc, flags_text = ctx.run([ctx.git, '-C', str(target), 'ls-files', '-v'])
    flags = flags_text.splitlines()
    index_rc, _ = ctx.run([ctx.git, '-C', str(target), 'ls-files', '--stage'])
    if rc or status.strip() or index_rc or flags_rc or any(line and (line[0].islower() or line[0] == 'S') for line in flags):
        raise ck.MinorConflict('target-index-not-provably-clean')
    if not re.fullmatch(r'[0-9a-f]{40}', head) or ctx._git_out('rev-parse', 'HEAD') != head:
        raise ck.MinorConflict('target-head-mismatch')
    target_branch = _target(record)
    tip = _ls_remote_tip(ctx, target_branch)
    if tip != head or ctx._git_out('rev-parse', 'refs/remotes/origin/' + target_branch) != tip:
        raise ck.MinorConflict('target-not-fresh-integration-tip')
    if _ancestor(ctx, str(record['start_head']), head) != 'met':
        raise ck.MinorConflict('original-start-not-in-target')
    for member in effective_members(ck, record):
        view = ck.project(record, member['version'])
        if ck._approved_remote_status(ctx, view) != 'met':
            raise ck.MinorConflict('target-remote-outside-approval')
        if member.get('start_head') and _ancestor(ctx, member['start_head'], head) != 'met':
            raise ck.MinorConflict('member-start-not-in-target')
        pull = ck._gh_json(ctx, str(record['repo']), 'pr', 'view', member['source_branch'], '--json', 'state,mergeCommit')
        if pull is ck.GH_NOT_FOUND:
            continue
        if not isinstance(pull, dict):
            raise ck.MinorConflict('member-history-cannot-verify')
        if pull.get('state') == 'MERGED':
            merge_info = pull.get('mergeCommit')
            if not isinstance(merge_info, dict):
                raise ck.MinorConflict('member-history-cannot-verify')
            merge = merge_info.get('oid', '')
            tag = str(member.get('tag') or member['version'])
            if _ancestor(ctx, merge, head) != 'met':
                raise ck.MinorConflict('member-release-history-not-in-target')
            if (member.get('approvals') or {}).get('conditional_outcome') is None:
                local_rc, _ = ctx.run([ctx.git, '-C', str(ctx.root), 'rev-parse', '--verify', '-q', 'refs/tags/' + tag])
                if local_rc == 1 and _tag_in(ctx, tag, head) == 'unmet':
                    # Mid-train: merged, tag exists nowhere yet; the merge in the head is the history.
                    continue
            if (member.get('approvals') or {}).get('conditional_outcome') is not None:
                # A captured conditional decline is anchored at its verified merge, never a tag.
                state, anchor = completion_anchor(ck, ctx, record, member)
                history_ok = state == 'met' and bool(anchor) and _ancestor(ctx, anchor, head) == 'met'
            else:
                tag_rc, _ = ctx.run([ctx.git, '-C', str(ctx.root), 'merge-base', '--is-ancestor', 'refs/tags/' + tag, head])
                tag_status = {0: 'met', 1: 'unmet', -1: 'cannot-verify'}.get(tag_rc)
                if tag_status is None:
                    tag_status = _tag_in(ctx, tag, head)
                history_ok = tag_status == 'met' and ck._release_status(ctx, str(record['repo']), tag) == 'met'
            if not history_ok:
                raise ck.MinorConflict('member-release-history-not-in-target')
    major, minor = parse_minor(ck, record['minor'])
    plans = {plan.version: plan for plan in scan_plans(target, major, minor)}
    if any(member['version'] not in plans or not member_identity_ok(ck, member, plans[member['version']])
           for member in effective_members(ck, record)):
        raise ck.MinorConflict('target-frozen-plan-mismatch')
    return ctx


def cmd_record_controller_handoff(ck: ModuleType, args: argparse.Namespace) -> int:
    target = Path(args.to)
    # An exact completed retry can resolve at the surviving destination after source removal.
    start = Path(args.repo) if Path(args.repo).is_dir() else target
    ctx = ck.RepoContext(start, ck.Budget(MINOR_BUDGET_SECONDS))
    path = record_file(ck, ctx, args.minor)
    record = ck.read_record(ctx, path)
    if record is None:
        raise ck.MinorConflict('minor-record-unavailable')
    identity = controller_identity(ck, ctx, record, path)
    binding = record.get('implementation_controller') or {}
    same = (identity['repo_root'] == str(target.resolve()) and identity['generation'] == args.expected_generation + 1
            and binding.get('previous_root') == str(Path(args.repo).resolve()) and binding.get('head') == args.head)
    if record.get('session_id') != args.session:
        raise ck.MinorConflict('session-mismatch')
    if same:
        ctx = ck.RepoContext(target, ck.Budget(MINOR_BUDGET_SECONDS))
        record = ck.read_record(ctx, path)
        require_controller(ck, ctx, record, path)
        if not _verified(ck, ctx, args.minor, record, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL):
            raise ck.MinorConflict('minor-authority-unverified')
        print('ALREADY TRANSFERRED ' + str(path))
        return 0
    if (identity['repo_root'] != str(ctx.root) or identity['repo_root'] != str(Path(args.repo).resolve())
            or identity['generation'] != args.expected_generation):
        raise ck.MinorConflict('controller-generation-mismatch')
    state = load_minor(ck, ctx, args.minor, args.session, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.record is None or state.forced or record.get('completed'):
        raise ck.MinorConflict('minor-not-transferable')
    _handoff_target(ck, ctx, record, target, args.head)
    if not args.apply:
        print('WOULD TRANSFER ' + json.dumps({'record': str(path), 'from': str(ctx.root),
              'to': str(target), 'generation': args.expected_generation + 1, 'head': args.head}, sort_keys=True))
        return 0
    # The pre-lease validation can spend most of the budget on a minor with many
    # members; the lease and the in-lease revalidation repeat that work on their own.
    ctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    with ck.minor_transaction(record):
        if ck.lock_live(path):
            raise ck.MinorConflict('runner-live')
        _handoff_target(ck, ctx, record, target, args.head)
        record['implementation_controller'] = {**identity, 'repo_root': str(target),
            'generation': args.expected_generation + 1, 'previous_root': str(ctx.root),
            'head': args.head, 'at': ck._now()}
        record['approvals_hmac'] = _sign(ck, record, ck._secret(create=False) or b'')
        ck._write_record(path, record)
    print('TRANSFERRED ' + str(path))
    return 0


def record_file(ck: ModuleType, rctx: RepoContext, token: str) -> Path:
    matches = minor_candidates(ck, rctx, token)
    if len(matches) > 1:
        raise ck.MinorConflict('multiple-minor-authorities')
    return matches[0] if matches else rctx.scoped_record_path('minor:' + token)


def minor_record_path(ck: ModuleType, args: argparse.Namespace) -> Path:
    parse_minor(ck, args.minor)
    return record_file(ck, repo_context(ck, args), args.minor)


def load_minor(
    ck: ModuleType, rctx: RepoContext, token: str, session: str | None, *, accept_completed: bool = False,
    minor_protocol: int | None = None, execution_protocol: int | None = None,
) -> MinorState:
    """Load and verify the schema-2 record for `token`.

    Integrity (any failure is `record-tampered`): outside every working tree,
    `schema` 2 with `scope` "minor" and this `minor`, a verifying HMAC, and every
    member, found BY VERSION across the canonical, legacy, and archive layouts,
    hashing to its frozen `plan_sha256`. Then validity: marked complete is
    ignored (there is no expiry); bound to another session is ignored until a
    resume paste adopts it; a pause is PAUSED; an open blocker is BLOCKED; and a
    member now owned by another run is `BLOCKED: owned-by-another-run (vX.Y.Z)`.
    A blocker recorded against one member reads `BLOCKED: <category> (vX.Y.Z)`.
    `accept_completed` keeps a completed record loaded, so `check-minor` still
    reports `MINOR COMPLETE` after it marked the record complete.
    """
    state = MinorState()
    try:
        path = record_file(ck, rctx, token)
    except ck.MinorConflict as exc:
        if str(exc) != "record-tampered":
            raise
        state.forced = ck.TAMPERED
        return state
    if not path.is_file():
        return state
    record = ck.read_record(rctx, path)
    if record is not None:
        _require_amendment_protocol(ck, record, minor_protocol)
        _require_execution_protocol(ck, record, execution_protocol)
    if record is None or not _verified(ck, rctx, token, record, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL):
        refusal = _controller_refusal(ck, rctx, record, path) if record is not None else None
        state.forced = (f"BLOCKED: {refusal}", ck.EXIT_BLOCKED) if refusal else ck.TAMPERED
        return state
    if record.get("completed") and not accept_completed:
        state.notices.append("minor run record already complete ignored")
        return state
    if session and record.get("session_id") != session:
        state.notices.append("minor run record bound to another session; paste its resume line here")
        state.other_session = record
        return state
    state.record = record
    if record.get("pause"):
        state.forced = ("PAUSED", ck.EXIT_PAUSED)
        return state
    open_blockers = [b for b in record.get("blockers", []) if isinstance(b, dict) and b.get("open")]
    if open_blockers:
        first = open_blockers[0]
        version = first.get("version")
        suffix = f" ({version})" if isinstance(version, str) and PLAN_TOKEN_RE.match(version) else ""
        state.forced = (f"BLOCKED: {first.get('category')}{suffix}", ck.EXIT_BLOCKED)
        return state
    owned = _owned_member(ck, rctx, record, path)
    if owned:
        state.forced = (f"BLOCKED: {owned[0]} ({owned[1]})", ck.EXIT_BLOCKED)
    return state


MINOR_EXECUTION_PROTOCOL = 1
_EXECUTION_FIELDS = ("minor_execution_format", "minor_execution_permissions")
MINOR_AMENDMENT_PROTOCOL = 1
_AMENDMENT_FIELDS = ("minor_amendment_format", "minor_amendments", "minor_amendment_members")
_AMENDMENT_DESCRIPTOR_FIELDS = {"version", "plan_path", "plan_sha256", "source_branch", "target_branch", "release_version", "tag", "approvals"}
_AMENDMENT_PAGE_FIELDS = {"action", "scope", "record_nonce", "repo", "owner_session", "record_sha256",
                          "original_members_sha256", "controller", "push_remote_url", "integration_head",
                          "sequence", "previous_history_sha256", "members", "gap_migration", "spend_caps"}


def _amendment_digest(value: object) -> str:
    return hashlib.sha256(approval_binding.canonical(value)).hexdigest()


def _require_amendment_protocol(ck: ModuleType, record: dict, protocol: int | None) -> bool:
    if not any(name in record for name in _AMENDMENT_FIELDS):
        return False
    check = getattr(ck, "require_minor_amendment_protocol", None)
    if not callable(check) or getattr(ck, "MINOR_AMENDMENT_PROTOCOL", None) != MINOR_AMENDMENT_PROTOCOL:
        raise ck.MinorConflict("minor-amendment-consumer-incompatible")
    return check(record, protocol)


def _require_execution_protocol(ck: ModuleType, record: dict, protocol: int | None) -> bool:
    if not any(name in record for name in _EXECUTION_FIELDS):
        return False
    check = getattr(ck, "require_minor_execution_protocol", None)
    if not callable(check) or getattr(ck, "MINOR_EXECUTION_PROTOCOL", None) != MINOR_EXECUTION_PROTOCOL:
        raise ck.MinorConflict("minor-execution-consumer-incompatible")
    return check(record, protocol)


def _sign(ck: ModuleType, record: dict, key: bytes) -> str:
    """Legacy records keep their original sibling API; extensions require explicit participation."""
    if any(field in record for field in AUTHORITY_BRIDGE_FIELDS) and getattr(ck, "AUTHORITY_BRIDGE_PROTOCOL", None) != AUTHORITY_BRIDGE_PROTOCOL:
        raise ck.MinorConflict("bridge-consumer-incompatible")
    if CHECKPOINT_FIELD in record and (getattr(ck, "CHECKPOINT_PROTOCOL", None) != CHECKPOINT_PROTOCOL or getattr(approval_binding, "CHECKPOINT_PROTOCOL", None) != CHECKPOINT_PROTOCOL):
        raise ck.MinorConflict("checkpoint-consumer-incompatible")
    if "v415_t027_unmeasured" in record and getattr(ck, "T027_DISPOSITION_PROTOCOL", None) != 1:
        raise ck.MinorConflict("t027-consumer-incompatible")
    if _require_execution_protocol(ck, record, MINOR_EXECUTION_PROTOCOL):
        return ck._sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if _require_amendment_protocol(ck, record, MINOR_AMENDMENT_PROTOCOL):
        return ck._sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL)
    return ck._sign(record, key)


def _amendment_accepted_valid(ck: ModuleType, page: dict, accepted: object, *, capture: bool = False) -> bool:
    """Authenticate the immutable consumed decision, independent of later session changes."""
    try:
        fields = {"at", "page_sha256", "round_nonce", "code", "rendered_at", "text", "allow_short_reply", "authorization_context"}
        if not isinstance(accepted, dict) or set(accepted) != fields:
            return False
        key = ck._secret(create=False)
        if (key is None or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])
                or accepted["page_sha256"] != _amendment_digest(page)
                or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))
                or type(accepted["allow_short_reply"]) is not bool):
            return False
        context = accepted["authorization_context"]
        if (not isinstance(context, dict)
                or not approval_binding.capture_context_valid(context)
                or context["session_id"] != page["owner_session"]
                or context["prompt_sha256"] != approval_binding.digest(accepted["text"])
                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        allowed = {approval_page.plain_line("amend-minor", page["scope"]["minor"], accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        return accepted["text"] in allowed and (not capture or approval_binding.consumed_capture_valid(
            ck._runs_dir(), context, accepted["rendered_at"]))
    except (KeyError, TypeError, ValueError, OSError, approval_page.PageError):
        return False


def effective_members(ck: ModuleType, record: dict) -> list[dict]:
    """Return authenticated complete membership, retaining references for native state writers."""
    original = record.get("members")
    if not _require_amendment_protocol(ck, record, MINOR_AMENDMENT_PROTOCOL):
        return original if isinstance(original, list) else []
    key = ck._secret(create=False)
    if (getattr(ck, "MINOR_AMENDMENT_PROTOCOL", None) != MINOR_AMENDMENT_PROTOCOL or key is None
            or not hmac.compare_digest(str(record.get("approvals_hmac", "")), _sign(ck, record, key))
            or not isinstance(original, list) or not original):
        raise ck.MinorConflict("minor-amendment-unverified")
    runtime = record["minor_amendment_members"]
    seen = {m.get("version") for m in original if isinstance(m, dict)}
    descriptors = []
    prefix = []
    for sequence, entry in enumerate(record["minor_amendments"], 1):
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            raise ck.MinorConflict("minor-amendment-history-invalid")
        page = entry["page"]
        if (not isinstance(page, dict) or set(page) != _AMENDMENT_PAGE_FIELDS
                or page["action"] != "amend-minor" or page["scope"] != {"kind": "minor", "minor": record["minor"]}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or type(page["sequence"]) is not int or page["sequence"] != sequence
                or page["previous_history_sha256"] != _amendment_digest(prefix)
                or not _amendment_accepted_valid(ck, page, entry["accepted"])
                or not isinstance(page["members"], list) or not page["members"]):
            raise ck.MinorConflict("minor-amendment-history-invalid")
        for member in page["members"]:
            if not isinstance(member, dict) or set(member) != _AMENDMENT_DESCRIPTOR_FIELDS or member.get("version") in seen:
                raise ck.MinorConflict("minor-amendment-duplicate-member")
            seen.add(member["version"])
            descriptors.append(member)
        prefix.append(entry)
    if len(runtime) != len(descriptors):
        raise ck.MinorConflict("minor-amendment-runtime-invalid")
    for frozen, member in zip(descriptors, runtime):
        if not isinstance(member, dict):
            raise ck.MinorConflict("minor-amendment-runtime-invalid")
        for name in _AMENDMENT_DESCRIPTOR_FIELDS:
            if approval_binding.canonical(member.get(name)) == approval_binding.canonical(frozen[name]):
                continue
            archived = member.get("archived") or {}
            if (name in {"plan_path", "plan_sha256"} and isinstance(archived, dict)
                    and archived.get("from") == frozen["plan_path"]
                    and archived.get("original_sha256") == frozen["plan_sha256"]
                    and ((member.get("plan_path") == archived.get("plan_path")
                          and member.get("plan_sha256") == archived.get("plan_sha256"))
                         or (isinstance(archived.get("close_commit"), str)
                             and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", archived["close_commit"])
                             and isinstance(member.get("plan_path"), str)
                             and member["plan_path"].startswith("docs/archives/")
                             and Path(member["plan_path"]).name == Path(frozen["plan_path"]).name))):
                continue
            raise ck.MinorConflict("minor-amendment-descriptor-changed")
    return [*original, *runtime]


def member_classes(record: dict, member: dict) -> list[dict]:
    """New members receive explicit grants; old members retain their original projection."""
    own = (member.get("approvals") or {}).get("classes") or []
    if any(member is item or member.get("version") == item.get("version")
           for item in record.get("minor_amendment_members", [])):
        return list(own)
    return [*own, *((record.get("approvals") or {}).get("classes") or [])]


def member_authorization(record: dict, member: dict) -> dict:
    """The new member's authority originated in its own captured decision, with no old policy."""
    for entry in record.get("minor_amendments", []):
        if any(m["version"] == member.get("version") for m in entry["page"]["members"]):
            accepted = entry["accepted"]
            return {"authorization_context": accepted["authorization_context"],
                    "page_sha256": accepted["page_sha256"], "autonomy_policy": None}
    approvals = record.get("approvals") or {}
    return {name: approvals.get(name) for name in ("authorization_context", "page_sha256", "autonomy_policy")}


def check_minor_amendment_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every native write preserves history; only a consumed leased action appends authority."""
    had = any(name in previous for name in ck.MINOR_AMENDMENT_FIELDS)
    has = any(name in record for name in ck.MINOR_AMENDMENT_FIELDS)
    if not had and not has:
        return
    if had and not has:
        raise ck.MinorConflict("minor-amendment-history-removed")
    effective_members(ck, record)
    if had:
        effective_members(ck, previous)
        if [m.get("version") for m in previous["members"]] != [m.get("version") for m in record["members"]]:
            raise ck.MinorConflict("minor-amendment-original-members-changed")
    old = previous.get("minor_amendments", [])
    new = record["minor_amendments"]
    if len(new) < len(old) or approval_binding.canonical(new[:len(old)]) != approval_binding.canonical(old):
        raise ck.MinorConflict("minor-amendment-not-append-only")
    if len(new) == len(old):
        if len(previous.get("minor_amendment_members", [])) != len(record["minor_amendment_members"]):
            raise ck.MinorConflict("minor-amendment-runtime-changed")
        return
    active = ck._MINOR_LEASE.get()
    entry = new[-1]
    grant = {"entry_sha256": _amendment_digest(entry), "record_sha256": entry["page"]["record_sha256"]}
    if (len(new) != len(old) + 1 or not active or active.get("minor_amendment_append") != grant
            or active["expected"] != grant["record_sha256"]
            or not _amendment_accepted_valid(ck, entry["page"], entry["accepted"], capture=True)):
        raise ck.MinorConflict("minor-amendment-append-not-captured")
    def unchanged(value):
        return {k: v for k, v in value.items() if k not in {*ck.MINOR_AMENDMENT_FIELDS, "approvals_hmac"}}
    added = entry["page"]["members"]
    if (approval_binding.canonical(unchanged(previous)) != approval_binding.canonical(unchanged(record))
            or approval_binding.canonical(record["minor_amendment_members"])
               != approval_binding.canonical([*previous.get("minor_amendment_members", []), *added])
            or entry["page"]["original_members_sha256"] != _amendment_digest(previous["members"])):
        raise ck.MinorConflict("minor-amendment-unrelated-record-change")


def _verified(ck: ModuleType, rctx: RepoContext, token: str, record: dict, *, minor_protocol: int | None = None, execution_protocol: int | None = None) -> bool:
    key = ck._secret(create=False)
    try:
        _require_amendment_protocol(ck, record, minor_protocol)
        _require_execution_protocol(ck, record, execution_protocol)
        members = effective_members(ck, record)
        execution_permission_history(ck, record)
        authority_bridge_history(ck, rctx, record)
        authority_bridge_operation_history(ck, rctx, record)
    except (ck.MinorConflict, TypeError, ValueError, KeyError):
        return False
    if (
        key is None
        or record.get("schema") != ck.SCHEMA_MINOR
        or record.get("scope") != "minor"
        or record.get("minor") != token
        or not isinstance(members, list)
        or not members
        or not all(isinstance(m, dict) for m in members)
        or not hmac.compare_digest(str(record.get("approvals_hmac", "")), _sign(ck, record, key))
        or (CHECKPOINT_FIELD in record and not checkpoint_entry_valid(ck, rctx, record))
        or ("v415_t027_unmeasured" in record and not t027_entry_valid(ck, rctx, record))
    ):
        return False
    try:
        path = getattr(record, "record_path", rctx.scoped_record_path("minor:" + token))
        require_controller(ck, rctx, record, path)
    except ck.MinorConflict as exc:
        if str(exc) != "controller-mismatch" or not _retired_controller_ok(ck, rctx, record, path):
            return False
    major, minor = parse_minor(ck, token)
    try:
        by_version = {p.version: p for p in scan_plans(rctx.root, major, minor)}
    except MinorMalformed:
        return False
    for member in members:
        plan = by_version.get(str(member.get("version")))
        # Schema 2 is new in v4.13.6, so only the current hash rule applies.
        if plan is None or not member_identity_verified(ck, rctx, member, plan):
            return False
    return True


# Declared member rules. Every fact that differs between members of one minor run lives in
# this one table, keyed by the member's ORIGINAL frozen plan path AND its frozen plan hash
# (the record's `plan_sha256`, or the signed `archived.original_sha256` after an archive).
# Code asks `declared_rules` for a member and never branches on a version string, so a
# renumbered plan cannot inherit another plan's rules: its path or hash no longer matches,
# the lookup is empty, and every caller fails closed with a named reason. A new row is a
# reviewed data change; the approved plan text is never edited to carry it.
#
# Row keys: `original` (a plan admitted before any amendment), `evidence` (final evidence
# files excluded from the unchanged-task fingerprint), `no_change` (task id -> its literal
# target, optionally `extra_gates`, replacement `gates`, or `semantic: False`),
# `task_targets` (rows of [task ids, old literal, corrected literal]), `coordinator_outputs`
# (`after_start`: coordinator output additions are valid after publication start),
# `ci_read_correction` (the one reviewed read-reservation correction), and `execution`
# (the closed typed-execution eligibility: kind, role, paths, hook recipe, display summary).
_PLANS = "docs/releases/v4/v4.15/plans/"
_EVIDENCE = "docs/releases/v4/v4.15/development/"
_DECLARED_MEMBER_ROWS = (
    {"plan_path": _PLANS + "v4.15.0-instruction-necessity-review.md",
     "plan_sha256": "9a60e8e3d6d608306b431ff13d5dd5355d38c463bbcab16e0bd99b7118330dc8", "original": True,
     "evidence": [_EVIDENCE + "last-phase-evidence.md", _EVIDENCE + "v4.15.0-last-phase-evidence.md"],
     "no_change": {"T215": {"target": ".github/workflows/ci.yml",
                            "extra_gates": [["scripts/check_base_template_parity.py"]]}},
     "coordinator_outputs": {"after_start": True}},
    {"plan_path": _PLANS + "v4.15.1-adoption-model-adaptive-harness.md",
     "plan_sha256": "5a2fc4e94d87d3f7863b16224c80dee5973cade81172fcd0823a358f3532f451", "original": True,
     "evidence": [_EVIDENCE + "v4.15.1-last-phase-evidence.md"],
     "no_change": {"T114": {"target": ".github/workflows/ci.yml"}},
     "task_targets": [
         [["T101", "T105"], "docs/releases/v4/v4.16/development/detection-evidence.md", _EVIDENCE + "detection-evidence.md"],
         [["T102", "T103"], "docs/releases/v4/v4.16/development/injection-prototype.md", _EVIDENCE + "injection-prototype.md"],
         [["T104"], "docs/releases/v4/v4.16/development/profile-layer-trust-audit.md", _EVIDENCE + "profile-layer-trust-audit.md"],
         [["T106", "T109", "T110", "T112", "T113", "T115", "T116", "T117", "T118", "T119"],
          "docs/releases/v4/v4.16/development/last-phase-evidence.md", _EVIDENCE + "v4.15.1-last-phase-evidence.md"],
         [["T111"], "docs/releases/v4/v4.16/known-gaps.md", "docs/releases/v4/v4.15/known-gaps.md"],
         [["T107"], "docs/decisions/implemented/policy/2026-09-14-model-adaptive-runtime-platform-scope.md",
          "docs/decisions/proposed/policy/2026-10-31-model-adaptive-runtime-platform-scope.md"],
         [["T108"], "docs/decisions/implemented/policy/2026-09-14-model-adaptive-runtime-platform-scope.md",
          "docs/decisions/rejected/policy/2026-10-31-model-adaptive-runtime-platform-scope.md"]]},
    {"plan_path": _PLANS + "v4.15.2-adoption-harness-economics-and-portable-engineering-system.md",
     "plan_sha256": "bd1c0f917b1844cf47e903d7c9b40b7f4f5edf31a9c99591ef7a6215aa0ab835", "original": True,
     "task_targets": [
         [["T001", "T006"], "docs/releases/v4/v4.17/development/phase-1-evidence.md", _EVIDENCE + "v4.15.2-phase1-evidence.md"],
         [["T014"], "docs/releases/v4/v4.17/development/phase-2-evidence.md", _EVIDENCE + "v4.15.2-phase2-evidence.md"],
         [["T024"], "docs/releases/v4/v4.17/development/phase-3-evidence.md", _EVIDENCE + "v4.15.2-phase3-evidence.md"],
         [["T027"], "docs/releases/v4/v4.17/development/shared-agents-inventory.md", _EVIDENCE + "v4.15.2-shared-agents-inventory.md"],
         [["T041", "T055"], "docs/releases/v4/v4.17/development/claude-agents-evaluation.md",
          _EVIDENCE + "v4.15.2-claude-agents-evaluation.md"],
         [["T042"], "docs/releases/v4/v4.17/development/phase-4-evidence.md", _EVIDENCE + "v4.15.2-phase4-evidence.md"],
         [["T043", "T046", "T047", "T048", "T049", "T050", "T051", "T052"],
          "docs/releases/v4/v4.17/development/last-phase-evidence.md", _EVIDENCE + "v4.15.2-last-phase-evidence.md"],
         [["T044"], "docs/releases/v4/v4.17/known-gaps.md", "docs/releases/v4/v4.15/known-gaps.md"],
         [["T039"], "tests/integrations/test_org_materialization.py", "tests/installer/test_org_materialization.py"]]},
    {"plan_path": _PLANS + "v4.15.3-adoption-behavioral-harness-and-security-review-evidence.md",
     "plan_sha256": "97a8f0a291eb844deaa2daf679dd3b8176936f476cc98af662eb1c44931d2cbe", "original": True},
    {"plan_path": _PLANS + "v4.15.4-checker-evidence-and-diagnostics.md",
     "plan_sha256": "40abcad912dc8ee9b72866832103ae3f896bc597898ae63508bcdd002a85da2c", "original": True,
     "evidence": [_EVIDENCE + "v4.15.4-last-phase-evidence.md"],
     "no_change": {"T018": {"target": "scripts/ci/profiles.py"},
                   "T016": {"target": "docs/handbooks/handbooks.json", "semantic": False,
                            "gates": [["catalog/skills/documentation/technical-documentation/scripts/check_handbooks.py",
                                       "--root", "."]]}},
     "ci_read_correction": {"path": "scripts/ci/profiles.py", "checkpoint": "6a45a253c242a97e09bc953a764c024687042b67",
                            "restore_after": ["v4.15.2", "v4.15.3"],
                            "reason": "so v4.15.2 can update it under its own approved write scope"}},
    {"plan_path": _PLANS + "v4.15.5-adoption-token-economizer-and-agent-scripts.md",
     "plan_sha256": "85737162f8b8d6f37c3cd9b96d2fa0d95a50f13084d2a14d548a8087e2ce914d",
     "execution": {"kind": "hook-registration", "role": "implementation", "paths": ["catalog/hooks/settings.json"],
                   "recipe": {"hooks": {
                       "PostToolUse": [{"matcher": "Bash|Edit|Write|MultiEdit",
                                        "hooks": [{"type": "command", "command": "bash .claude/hooks/stuck-turn-notice.sh"}]}],
                       "PostToolUseFailure": [{"matcher": "Bash",
                                               "hooks": [{"type": "command", "command": "bash .claude/hooks/stuck-turn-notice.sh"}]}]}},
                   "summary": ("The displayed post-tool events call stuck-turn-notice to provide a nonblocking advisory notice "
                               "when a turn repeats failing commands or repeatedly changes one file.")}},
    {"plan_path": _PLANS + "v4.15.6-centralized-worktrees-and-machine-migration.md",
     "plan_sha256": "1101e20ca5823ca1f392324dae94174d47ffeba6c5d80eefaa137c1de382cafe",
     "execution": {"kind": "hook-registration", "role": "implementation", "paths": ["catalog/hooks/settings.json"],
                   "recipe": {"hooks": {
                       "PreToolUse": [{"matcher": "Bash|PowerShell",
                                       "hooks": [{"type": "command", "command": "bash .claude/hooks/worktree-policy.sh"}]}]}},
                   "summary": ("The displayed pre-tool event calls worktree-policy. This guard checks proposed worktree commands "
                               "against the configured location policy and can block commands that violate it.")}},
    {"plan_path": _PLANS + "v4.15.7-adoption-ci-speed-without-coverage-loss.md",
     "plan_sha256": "03103d49361bcbd284e2c59a2afdf32635505b11ab0f89e78bc9423474257c16",
     "execution": {"kind": "ci-execution", "role": "implementation",
                   "paths": [".github/workflows/ci.yml", ".github/workflows/post-merge.yml", ".pre-commit-config.yaml"]}},
    {"plan_path": _PLANS + "v4.15.8-extension-delivery.md",
     "plan_sha256": "e1eaa09f7e73faaa9ea3a47859cac6d9b2fefa332a2c27710d1634bc36df9634",
     "execution": {"kind": "ci-execution", "role": "coordinator",
                   "paths": [".github/workflows/ci.yml", ".github/workflows/post-merge.yml", ".github/workflows/release.yml",
                             ".github/workflows/nexus-hub-settings.yml", ".github/workflows/claude-usage-monitor.yml",
                             ".github/workflows/codex-usage-monitor.yml", ".github/workflows/copilot-usage-monitor.yml",
                             ".github/workflows/cursor-usage-monitor.yml", ".github/workflows/gemini-usage-monitor.yml"]}},
    {"plan_path": _PLANS + "v4.15.9-adoption-agent-cost-and-delegation.md",
     "plan_sha256": "b71ab3e55a452c13c29a968c40d34977f817e1e9175e83e57e09295d5aaadf38",
     "unmeasured_task": {
         "member": "v4.15.9", "task": "T027", "source_branch": "feat/v4.15.9-adoption-agent-cost-and-delegation",
         "evidence_path": _EVIDENCE + "v4.15.9-measured-effort-run.md",
         "title": "T027 effort measurement unmeasured under the no-Claude instruction",
         "evidence_text": """# v4.15.9 T027 Unmeasured Disposition

The T027 effort trial is unmeasured. No Claude Code sessions will run under the maintainer's no-Claude instruction. No Codex substitute counts as this measurement. No spending is granted. No performance, token, cost, or effort improvement is claimed.

The trial is deferred to a separately approved follow-up protocol. The T027 checkbox remains unchecked. This disposition does not waive any other task, test, integration, release, archive, or cleanup requirement.
""",
         "gap_body": """**Source phase**: v4.15.9 Phase 5, T027

**Plan reference**: v4.15.9-adoption-agent-cost-and-delegation.md, T027

**Reason**: The maintainer prohibits Claude Code sessions. The frozen T027 trial is unmeasured; no Codex substitute counts, no spending is granted, and no improvement is claimed.

**Suggested next step**: Obtain separate approval for a follow-up measurement protocol. Preserve this unmeasured result until that protocol has real evidence.
"""}},
)
# Fixed members the authority bridge may act for; declaration data like the rows above.
BRIDGE_NOTES_VERSION = "v4.15.6"
BRIDGE_BUDGET_VERSION = "v4.15.9"
MEMBER_DECLARATIONS = {(row["plan_path"], row["plan_sha256"]): row for row in _DECLARED_MEMBER_ROWS}


def declared_rules(plan_path: object, plan_sha256: object) -> dict | None:
    """The declared rules for exactly this original plan path and hash, or None."""
    if not isinstance(plan_path, str) or not isinstance(plan_sha256, str):
        return None
    return MEMBER_DECLARATIONS.get((plan_path, plan_sha256))


def declared_for_member(member: object) -> dict | None:
    """Rules for a record member, keyed by its original (pre-archive) path and frozen hash."""
    if not isinstance(member, dict):
        return None
    archived = member.get("archived")
    if isinstance(archived, dict):
        return declared_rules(archived.get("from"), archived.get("original_sha256"))
    return declared_rules(member.get("plan_path"), member.get("plan_sha256"))


def member_declares_execution(ck: ModuleType, record: dict, version: object) -> bool:
    """True when the named record member's declaration grants typed-execution eligibility."""
    try:
        member = next((m for m in effective_members(ck, record) if m.get("version") == version), None)
    except (ck.MinorConflict, TypeError, ValueError, KeyError):
        return False
    return bool((declared_for_member(member) or {}).get("execution"))


def declared_original_by_hash(plan_sha256: object) -> dict | None:
    """Rules of the original member whose frozen plan hash this is (display-side lookup)."""
    rows = [r for r in MEMBER_DECLARATIONS.values() if r["plan_sha256"] == plan_sha256 and r.get("original")]
    return rows[0] if len(rows) == 1 else None


def declared_frozen_plan_paths() -> frozenset[str]:
    """Active paths of every declared original plan."""
    return frozenset(r["plan_path"] for r in MEMBER_DECLARATIONS.values() if r.get("original"))


def declared_task_target(rules: dict | None, task_id: object, old: object) -> str | None:
    """The reviewed corrected literal for one (task, old literal) pair, or None."""
    for tasks, literal, corrected in (rules or {}).get("task_targets", ()):
        if literal == old and task_id in tasks:
            return corrected
    return None


# The folders under a minor's active tree whose `<version>-` entries one member owns
# (completion contract, "Member archive"); everything else in the tree is shared.
MEMBER_OWNED_DIRS = ("plans", "development", "development/history", "research", "analysis")


def member_identity_ok(ck: ModuleType, member: dict, plan: Plan) -> bool:
    """True when `plan` is the member's frozen plan or its signed member-archive copy.

    A member archived on release keeps its frozen `plan_sha256`; the archive signs the
    archived path and hash beside it in `archived`, and only that exact path with that
    exact hash counts. A member without `archived` verifies exactly as before.
    """
    digest = ck.plan_hash_text(plan.text)
    if digest == member.get("plan_sha256"):
        return True
    archived = member.get("archived")
    return (isinstance(archived, dict) and plan.rel == archived.get("plan_path")
            and digest == archived.get("plan_sha256"))


_STATUS_LINE_RE = re.compile(r"\*\*Status\*\*:[ \t]*(\S.*)?\Z")
_SUPERSEDED_BY_RE = re.compile(r"\*\*Superseded by\*\*:[ \t]*\S.*\Z")


def superseded_only_change(before: str, after: str) -> bool:
    """True when `after` is `before` with only its header status marked superseded.

    Allowed: the one `**Status**:` line before the first `## ` heading becomes
    `**Status**: superseded`, and at most one `**Superseded by**: <text>` line is
    inserted directly after it. Any other difference is refused (BG-13).
    """
    old = before.replace("\r\n", "\n").split("\n")
    new = after.replace("\r\n", "\n").split("\n")

    def status_index(lines: list[str]) -> int | None:
        header = []
        for index, line in enumerate(lines):
            if line.startswith("## "):
                break
            if _STATUS_LINE_RE.match(line):
                header.append(index)
        return header[0] if len(header) == 1 else None

    at, now = status_index(old), status_index(new)
    if at is None or now != at or new[now] != "**Status**: superseded" or old[at] == new[now]:
        return False
    expected = old[:at] + [new[now]]
    if len(new) == len(old) + 1 and _SUPERSEDED_BY_RE.match(new[now + 1]):
        expected.append(new[now + 1])
    return new == expected + old[at + 1:]


def member_identity_verified(ck: ModuleType, rctx: RepoContext, member: dict, plan: Plan) -> bool:
    """`member_identity_ok`, or the frozen plan marked superseded after it was frozen.

    The approved text is found by the frozen hash in the history of the plan's
    current path; only `superseded_only_change` differences are accepted (BG-13).
    """
    if member_identity_ok(ck, member, plan):
        return True
    frozen = [member.get("plan_sha256")]
    archived = member.get("archived")
    if isinstance(archived, dict) and plan.rel == archived.get("plan_path"):
        frozen.append(archived.get("plan_sha256"))
    for digest in frozen:
        if not isinstance(digest, str) or not digest:
            continue
        approved = ck.approved_plan_text(rctx, plan.rel, digest)
        if approved is not None and superseded_only_change(approved, plan.text):
            return True
    return False


def _v415_original_identity(ck: ModuleType, rctx: RepoContext, parent: dict, member: dict,
                            plan: Plan | None = None) -> tuple[Plan, Plan] | None:
    """Authenticate current membership and recover only the compiled original frozen identity."""
    if (not isinstance(parent, dict) or not isinstance(member, dict) or (plan is not None and not isinstance(plan, Plan))
            or parent.get("repo") != "bendourthe/Nexus-Hub" or parent.get("minor") != "v4.15"):
        return None
    try:
        if rctx.key_repo != "bendourthe/nexus-hub" or not _verified(ck, rctx, "v4.15", parent, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL):
            return None
        matches = [m for m in parent["members"] if m.get("version") == member.get("version")]
        if len(matches) != 1 or approval_binding.canonical(matches[0]) != approval_binding.canonical(member):
            return None
        current = [p for p in scan_plans(rctx.root, 4, 15) if p.version == member["version"]]
        if len(current) != 1 or (plan is not None and current[0] != plan):
            return None
        plan = current[0]
        if not member_identity_ok(ck, member, plan):
            return None
        original = plan
        if "archived" in member:
            archived = member["archived"]
            entries = archive_entries(archived)
            if (not isinstance(archived, dict) or plan.rel != archived.get("plan_path")
                    or entries is None or not isinstance(entries.get(plan.rel), str)):
                return None
            original = _signed_original_plan(rctx, parent, member, plan, ck)
            if original is None:
                return None
        elif plan.rel != member.get("plan_path"):
            return None
        rules = declared_rules(original.rel, ck.plan_hash_text(original.text))
        if rules is None or not rules.get("original"):
            return None
        return plan, original
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ObservationUnavailable,
            ck.Malformed, ck.MinorConflict):
        return None


def _identity_rules(ck: ModuleType, identity: tuple[Plan, Plan] | None) -> dict | None:
    """The declared rules of an authenticated original identity."""
    return declared_rules(identity[1].rel, ck.plan_hash_text(identity[1].text)) if identity else None


def _after_start_outputs(member: dict) -> bool:
    """True when the member's declaration allows coordinator output additions after its start."""
    return bool(((declared_for_member(member) or {}).get("coordinator_outputs") or {}).get("after_start"))


def _ci_read_rule(member: dict) -> dict | None:
    """The declared reviewed read-reservation correction of a record member, if any."""
    return (declared_for_member(member) or {}).get("ci_read_correction")


def v415_task_authority(ck: ModuleType, rctx: RepoContext, parent: dict, member: dict, plan: Plan):
    """Issue a separate immutable identity; existing archive predicates judge history.

    The ordinary projection carries no trust marker. Original/current identities
    are authenticated independently, and the token names the actual evaluation tree.
    """
    identity = _v415_original_identity(ck, rctx, parent, member, plan)
    if identity is None:
        return None
    plan, original = identity
    try:
        root, rel, digest = rctx.root, plan.rel, ck.plan_hash_text(plan.text)
        retired = False
        if member.get("implementation") is not None:
            ctx, status, retired = _worker_context(ck, rctx, parent, member, rctx.budget)
            if ctx is None or status != "met":
                return None
            root, rel, digest = ctx.root, ctx.rel, ctx.plan_hash()
        merge = tree = None
        if retired:
            state, candidate = _merge_commit(ck, rctx, parent["repo"], member["source_branch"])
            integration = _integration_ref(rctx, _target(parent))
            if (state == "merged" and candidate and integration
                    and _ancestor(rctx, candidate, integration) == "met" and _ancestor(rctx, candidate, "HEAD") == "met"
                    and _historical_claim_status(rctx, member, candidate, parent, ck) == "met"):
                merge, tree = candidate, rctx._git_out("rev-parse", candidate + "^{tree}")
        return ck._v415_task_authority(root=root, repo=parent["repo"], minor=parent["minor"],
                                      member=member["version"], original_sha256=ck.plan_hash_text(original.text),
                                      plan_rel=rel, plan_sha256=digest, record_nonce=parent.get("nonce"),
                                      member_start_head=member.get("start_head"),
                                      implementation_sha256=_manifest_implementation_sha256(member),
                                      source_branch=member.get("source_branch"), target_branch=member.get("target_branch"),
                                      historical_merge=merge, historical_tree=tree,
                                      rules=_identity_rules(ck, identity))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ObservationUnavailable,
            ck.Malformed, ck.MinorConflict):
        return None


def member_moves(version: str, tree: str, tracked: list[str], plan_rel: str | None = None) -> list[tuple[str, str]]:
    """(old prefix, new prefix) for every path member `version` owns in the active `tree`.

    Owned: the frozen plan (`plan_rel`), and each entry directly under one of
    MEMBER_OWNED_DIRS whose name starts with exactly `<version>-`, so `v4.14.1-` never
    matches `v4.14.10-`. `tracked` lists repository-relative files. The new prefix
    mirrors the final archive layout, so the minor close composes with it.
    """
    major, minor = minor_of(version)
    dest = ARCHIVE_TREE.format(M=major, m=minor)
    owned: set[str] = set()
    for rel in tracked:
        if not rel.startswith(tree + "/"):
            continue
        if plan_rel and rel == plan_rel and rel.startswith(f"{tree}/plans/"):
            owned.add(rel)
        for folder in MEMBER_OWNED_DIRS:
            base = f"{tree}/{folder}/"
            if rel.startswith(base):
                entry = rel[len(base):].split("/", 1)[0]
                if entry.startswith(version + "-"):
                    owned.add(base + entry)
    return [(old, dest + old[len(tree):]) for old in sorted(owned)]


# Pauses (seconds) before retrying a typed ownership decision whose record snapshot changed.
_OWNERSHIP_RETRY_DELAYS = (0.2, 0.5, 1.0)


def _sleep(seconds: float) -> None:
    import time
    time.sleep(seconds)


@contextmanager
def _execution_ownership_reader(ck: ModuleType, rctx: RepoContext) -> Iterator[tuple[list[Path], Callable[[Path], dict | None], str]]:
    """Share provenance only within one typed ownership decision; read every record fresh."""
    store = ck._runs_dir()

    def inventory() -> tuple[bool, list[Path]]:
        try:
            store.stat()
        except FileNotFoundError:
            return False, []
        return True, sorted(path for path in store.iterdir() if path.name.endswith('.json') and not path.name.endswith('.gate.json'))

    try:
        existed, paths = inventory()
        common = _common_dir(rctx, rctx.root)
        if not common:
            raise ck.MinorConflict('controller-ownership-unavailable')
        active = True
        with ck.record_read_batch(rctx, paths) as fresh_read:
            baseline = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
            def read(path: Path) -> dict | None:
                if not active or path not in baseline:
                    raise ObservationUnavailable('record.provenance')
                expected = baseline[path]
                if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                    raise ObservationUnavailable('record.provenance')
                record = fresh_read(path)
                if (hashlib.sha256(path.read_bytes()).hexdigest() != expected
                        or (isinstance(record, ck.MinorSnapshot) and record.loaded_sha256 != expected)):
                    raise ObservationUnavailable('record.provenance')
                return record

            try:
                yield paths, read, common
            finally:
                active = False
            if inventory() != (existed, paths) or any(
                    hashlib.sha256(path.read_bytes()).hexdigest() != baseline[path] for path in paths) or inventory() != (existed, paths):
                raise ObservationUnavailable('record.provenance')
            if _common_dir(rctx, rctx.root) != common:
                raise ObservationUnavailable('record.provenance')
    except OSError as exc:
        raise ObservationUnavailable('record.provenance') from exc


def _owned_member(ck: ModuleType, rctx: RepoContext, record: dict, own: Path) -> tuple[str, str] | None:
    """(blocker category, version) for the first member another run owns or that cannot be decided."""
    ours = {str(m.get("source_branch")) for m in effective_members(ck, record)}
    heads = _feat_heads(ck, rctx)
    integration = _integration_ref(rctx, str((record.get("approvals") or {}).get("target_branch") or "develop"))
    major, minor = parse_minor(ck, str(record.get("minor")))
    try:
        by_version = {p.version: p for p in scan_plans(rctx.root, major, minor)}
    except MinorMalformed:
        # cannot tell: stop, never guess
        return "platform-unavailable", str(effective_members(ck, record)[0].get("version"))
    typed = any(name in record for name in _EXECUTION_FIELDS)

    def decide(discovery) -> tuple[str, str] | None:
        for member in effective_members(ck, record):
            plan = by_version.get(str(member.get("version")))
            reason = None if plan is None else (ownership(ck, rctx, plan, heads, integration, ours, own) if discovery is None else ownership(ck, rctx, plan, heads, integration, ours, own, discovery=discovery))
            if reason == "owned-by-another-run":
                return reason, plan.version
            if reason == "cannot-verify-owned":
                return "platform-unavailable", plan.version
        return None

    if not typed:
        return decide(None)
    # The typed reader fails closed when any shared run record changes during one decision.
    # Parallel workers rewrite records routinely, so a changed snapshot is retried as a whole
    # a bounded number of times; persistent drift still fails closed on the last attempt.
    for delay in _OWNERSHIP_RETRY_DELAYS:
        try:
            with _execution_ownership_reader(ck, rctx) as discovery:
                return decide(discovery)
        except ObservationUnavailable as exc:
            if exc.args != ('record.provenance',):
                raise
            _sleep(delay)
    with _execution_ownership_reader(ck, rctx) as discovery:
        return decide(discovery)


def _membership_or_exit(ck: ModuleType, rctx: RepoContext, token: str, spec: dict) -> tuple[Membership, str] | int:
    """Members for a page, or the exit code of the refusal that stops the round."""
    own = record_file(ck, rctx, token)
    if ck.lock_live(own):
        return ck._blocked(f"owned-by-another-run ({token})")
    live = load_minor(ck, rctx, token, None, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if live.record is not None:
        print(f"BLOCKED: approval-not-covered (minor record {token} is live; resume or complete it)")
        return ck.EXIT_BLOCKED
    repo = str(spec.get("repo") or hosting_repo(ck, rctx))
    try:
        membership = resolve_members(
            ck,
            rctx,
            token,
            integration_branch=str(spec.get("target_branch") or "develop"),
            frozen_repo=repo or None,
            own=own,
        )
    except MinorMalformed as exc:
        print(f"MALFORMED: {exc}")
        return EXIT_MINOR_MALFORMED
    undecidable = membership.undecidable()
    if undecidable:
        return ck._blocked(f"platform-unavailable ({undecidable[0].version})")
    if not membership.members:
        print(f"No queued plans in {token}")
        return EXIT_EMPTY
    for plan in membership.members:
        existing = [p for p in plan_records(ck, rctx, plan.rel) if p.is_file()]
        if existing:
            # Two authorities never merge: the per-plan record is retired first.
            print(f"BLOCKED: approval-not-covered (per-plan record exists for {plan.version})")
            print(f"retire it with: check_plan_completion.py record retire {plan.rel}")
            return ck.EXIT_BLOCKED
    return membership, repo


def cmd_members(ck: ModuleType, args: argparse.Namespace) -> int:
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    own = load_minor(ck, rctx, token, None, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    ours = {str(m.get("source_branch")) for m in (effective_members(ck, own.record) if own.record else [])}
    # Only a verified record of this minor is "ours"; any other one still owns its versions.
    own_path = record_file(ck, rctx, token) if own.record is not None else None
    try:
        membership = resolve_members(
            ck,
            rctx,
            token,
            integration_branch=args.integration_branch,
            frozen_repo=(own.record or {}).get("repo"),
            ours=ours,
            own=own_path,
        )
    except MinorMalformed as exc:
        print(f"MALFORMED: {exc}")
        return EXIT_MINOR_MALFORMED
    for plan, reason in membership.excluded:
        print(f"{plan.version} {reason}", file=sys.stderr)
    if not membership.members:
        print(f"No queued plans in {token}")
        return EXIT_EMPTY
    for plan in membership.members:
        print(plan.rel)
    return 0


def covering_minor(ck: ModuleType, rctx: RepoContext, version: str) -> str | None:
    """The minor token whose valid, uncompleted record lists `version`, else None.

    A paused or blocked record still covers its members: it is the one authority
    until it completes, expires, or fails its integrity check.
    """
    match = re.match(r"^v?(\d+)\.(\d+)\.\d+$", version)
    if not match:
        return None
    token = f"v{int(match.group(1))}.{int(match.group(2))}"
    state = load_minor(ck, rctx, token, None, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    members = effective_members(ck, state.record) if state.record else []
    return token if any(m.get("version") == version for m in members) else None


def _round_key(rctx: RepoContext, token: str) -> str:
    return rctx.scoped_record_path("minor:" + token).stem


def cmd_record_render(ck: ModuleType, args: argparse.Namespace) -> int:
    mode = ck.render_mode(args)  # a flag conflict is refused before any round opens
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    if getattr(args, "member", None) is not None and args.action not in ("answer", "supplement-scope", "permit-manifest", "permit-outputs", "correct-ci-read", "correct-read", "permit-member-execution-paths", "permit-member-paths", "withdraw-implementation", "defer-t027-unmeasured", "reconcile-member-checkpoint"):
        raise ck.Malformed("--member requires --action answer, supplement-scope, permit-manifest, permit-outputs, correct-ci-read, correct-read, permit-member-paths or withdraw-implementation")
    if (getattr(args, "head", None) is not None or getattr(args, "checkpoint_scope", None) is not None) and args.action != CHECKPOINT_ACTION:
        raise ck.Malformed("--head and --scope require reconcile-member-checkpoint")
    if getattr(args, "path", None) is not None and args.action != "correct-read":
        raise ck.Malformed("--path requires --action correct-read")
    if getattr(args, "gap", None) is not None and args.action != "defer-t027-unmeasured":
        raise ck.Malformed("--gap requires --action defer-t027-unmeasured")
    if getattr(args, "execution", None) is not None and args.action != "permit-member-execution-paths":
        raise ck.Malformed("--execution requires --action permit-member-execution-paths")
    if getattr(args, "paths", None) is not None and args.action != "permit-member-paths":
        raise ck.Malformed("--paths requires --action permit-member-paths")
    if getattr(args, "outputs", None) is not None and args.action != "permit-outputs":
        raise ck.Malformed("--outputs requires --action permit-outputs")
    if getattr(args, "merge", None) is not None and args.action != "supplement-scope":
        raise ck.Malformed("--merge requires --action supplement-scope")
    if getattr(args, "added_class", None) is not None and args.action != "add-class":
        raise ck.Malformed("--class requires --action add-class")
    if getattr(args, "amendment", None) is not None and args.action != "amend-minor":
        raise ck.Malformed("--amendment requires --action amend-minor")
    if args.action == "create":
        if not args.approvals:
            raise ck.Malformed("record render --action create needs --approvals")
        spec = minor_spec(ck, args.approvals)
        found = _membership_or_exit(ck, rctx, token, spec)
        if isinstance(found, int):
            return found
        page = create_page(ck, rctx, token, spec, *found)
        display = page_display(
            rctx.root, token, [(p.version, p.rel, p.text) for p in found[0].members], earlier=True,
            summary=summary_input(ck, rctx.root, getattr(args, "summary", None)),
        )
    elif args.action in ("answer", "pause", "resume"):
        record = _record_for_action(ck, rctx, token, args.action, args.session)
        if isinstance(record, int):
            return record
        page = (answer_page(ck, token, record, args.blocker, getattr(args, "member", None), rctx, getattr(args, "conditional_outcome", None))
                if args.action == "answer" else action_page(token, args.action, str(record.get("nonce", ""))))
        display = None
    elif args.action == "amend-minor":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = amendment_page(ck, rctx, token, record, getattr(args, "amendment", None))
        display = None
    elif args.action == CHECKPOINT_ACTION:
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = checkpoint_page(ck, rctx, token, record, args.member, args.head, _member_paths_input(ck, args.checkpoint_scope))
        display = None
    elif args.action == AUTHORITY_BRIDGE_ACTION:
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        if token != "v4.15" or not getattr(args, "authority", None) or getattr(args, "member", None) is not None:
            raise ck.Malformed("the fixed supplement needs only --minor v4.15 and --authority")
        page = authority_bridge_page(ck, rctx, record, _bridge_input(args.authority))
        display = None
    elif args.action == "defer-t027-unmeasured":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = t027_page(ck, rctx, record, token, args.member, args.gap)
        display = None
    elif args.action == "add-class":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = add_class_page(ck, token, record, getattr(args, "added_class", None))
        display = None
    elif args.action == "supplement-scope":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = supplement_scope_page(ck, rctx, token, record, getattr(args, "member", None), getattr(args, "merge", None))
        display = None
    elif args.action == "permit-manifest":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = manifest_permission_page(ck, rctx, token, record, getattr(args, "member", None))
        display = None
    elif args.action == "permit-member-execution-paths":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        try:
            value = _execution_json(Path(args.execution).read_text(encoding="utf-8"))
        except (OSError, TypeError, MinorMalformed) as exc:
            raise ck.Malformed("minor-execution-request-unreadable") from exc
        page = execution_permission_page(ck, rctx, token, record, getattr(args, "member", None), value)
        display = None
    elif args.action == "permit-member-paths":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = member_paths_page(ck, rctx, token, record, getattr(args, "member", None), _member_paths_input(ck, getattr(args, "paths", None)))
        if page is None:
            raise ck.Malformed("member-paths-already-present")
        display = None
    elif args.action == "correct-read":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = read_correction_page(ck, rctx, token, record, getattr(args, "member", None), getattr(args, "path", None))
        if page is None:
            raise ck.Malformed("read-correction-already-present")
        display = None
    elif args.action == "withdraw-implementation":
        record = _record_for_add_class(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = withdrawal_page(ck, rctx, token, record, getattr(args, "member", None))
        display = None
    elif args.action == "permit-outputs":
        record = _record_for_v415_permission(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        try:
            value = json.loads(Path(args.outputs).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            raise ck.Malformed("permit-outputs needs a readable --outputs JSON file") from None
        page = v415_output_permission_page(ck, rctx, token, record, getattr(args, "member", None), value)
        display = None
    elif args.action == "correct-ci-read":
        record = _record_for_v415_permission(ck, rctx, token, args.session)
        if isinstance(record, int):
            return record
        page = v415_ci_read_correction_page(ck, rctx, token, record, getattr(args, "member", None))
        display = None
    else:
        raise ck.Malformed("a minor record supports create, answer, pause, resume, add-class, supplement-scope, permit-manifest, permit-outputs or correct-ci-read")
    session = None if args.session == "auto" else args.session
    blocker = args.blocker if args.action == "answer" else None
    try:
        pending = approval_binding.render(
            ck._runs_dir(),
            _round_key(rctx, token),
            ck._secret(create=True) or b"",
            action=args.action,
            scope=token,
            page=page,
            session=session,
            blocker=blocker,
            platform=args.platform,
            allow_short_reply=mode == "question",
            host_transcript=Path(args.host_transcript) if getattr(args, 'host_transcript', None) else None,
            allowed_cwds=ck._host_cwds(rctx),
            recovery_condition=approval_binding.resume_condition(record) if args.action == 'resume' else None,
            check=lambda pending: approval_page.render_page(
                approval_page.render_data(pending, scope=token, blocker=blocker, display=display)
            ),
            describe=lambda pending: approval_page.summary_block(
                approval_page.render_data(pending, scope=token, blocker=blocker, display=display)
            ),
            deadline=rctx.budget.deadline,
        )
    except approval_binding.Refusal as refusal:
        return ck._refused(refusal.reason)
    except approval_page.PageError as exc:
        print(f"approval page not rendered: {exc}", file=sys.stderr)
        return ck.EXIT_MALFORMED
    data = approval_page.render_data(pending, scope=token, blocker=blocker, display=display)
    if pending.get('transcript_source') is not None:
        return ck.emit_approval(data, mode, pending)
    return approval_page.emit(data, mode)


def _consume(ck: ModuleType, rctx: RepoContext, token: str, action: str, page: dict, session: str,
             required_session: str | None = None, *, text: str | None = None,
             recovery_record: dict | None = None) -> tuple[dict, str] | int:
    try:
        condition = (approval_binding.resume_condition(recovery_record)
                     if action == 'resume' and recovery_record is not None else None)
        if action in {'add-class', _EXECUTION_ACTION, 'resume', AUTHORITY_BRIDGE_ACTION}:
            recovered = approval_binding.recover_consumed_round(ck._runs_dir(), _round_key(rctx, token),
                ck._secret(create=False), action=action, live_page=page, session=session,
                required_session=required_session, pasted_line=text,
                ancestor_record=recovery_record if action in {'add-class', AUTHORITY_BRIDGE_ACTION} else None,
                allowed_cwds=ck._host_cwds(rctx), historical_cwds=ck.historical_host_cwds(recovery_record or {}),
                recovery_condition=condition, deadline=rctx.budget.deadline)
            if recovered is not None:
                return recovered
        return approval_binding.consume(
            ck._runs_dir(),
            _round_key(rctx, token),
            ck._secret(create=False),
            action=action,
            live_page=page,
            session=session,
            required_session=required_session,
            pasted_line=text,
            allowed_cwds=ck._host_cwds(rctx),
            recovery_condition=condition,
            deadline=rctx.budget.deadline,
        )
    except approval_binding.Refusal as refusal:
        return ck._refused(refusal.reason)


def _exact_execution_owner_result(ck: ModuleType, record: dict, page: dict, round_nonce: str | None = None) -> dict | None:
    """A verified historical result or exact current authority can satisfy a request."""
    history = execution_permission_history(ck, record, capture=True)
    if round_nonce is not None:
        for entry in history:
            if (entry['accepted']['round_nonce'] == round_nonce
                    and approval_binding.canonical(entry['page']) == approval_binding.canonical(page)):
                return entry
    for entry in reversed(history):
        if entry['page']['member'] == page.get('member'):
            return entry if approval_binding.canonical(entry['page']) == approval_binding.canonical(page) else None
    return None


def _finish_owner_recovery(ck: ModuleType, rctx: RepoContext, token: str, session: str,
                           action: str, *, name: str | None = None, member: str | None = None) -> None:
    """Prune only captures whose exact result survives fresh native verification."""
    secret = ck._secret(create=False)
    if secret is None:
        return
    key = _round_key(rctx, token)
    pending_rounds = [row for row in approval_binding.used_recovery_rounds(ck._runs_dir(), key, secret)
                      if row.get('action') == action]
    if not pending_rounds:
        return
    _context, saved = ck.resolve_minor_controller(record_file(ck, rctx, token), session,
        minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    for pending in pending_rounds:
        page = pending['page']
        same_owner = pending.get('session') == saved['session_id']
        ancestral_class = not same_owner and action in {'add-class', _EXECUTION_ACTION, 'resume', AUTHORITY_BRIDGE_ACTION} and approval_binding.continuation_ancestor_valid(
            ck._runs_dir(), saved, pending.get('session'), saved['session_id'])
        if (pending.get('action') != action or not (same_owner or ancestral_class)
                or page.get('record_nonce') != saved['nonce']
                or not approval_binding.consumed_capture_valid(ck._runs_dir(), pending.get('capture'), pending['rendered_at'])):
            continue
        if action == 'add-class':
            exact = action_page(token, action, saved['nonce'])
            exact['class'] = name
            complete = name in _classes(saved) and page == exact
        elif action == _EXECUTION_ACTION:
            complete = page.get('member') == member and _exact_execution_owner_result(ck, saved, page, pending['nonce']) is not None
        elif action == AUTHORITY_BRIDGE_ACTION:
            complete = any(entry['page'] == page and entry['accepted']['round_nonce'] == pending['nonce']
                           and entry['accepted']['authorization_context'] == pending['capture']
                           for entry in authority_bridge_history(ck, rctx, saved))
        else:
            resume_sequence = next((index for index, entry in enumerate(saved.get('continuations', []), 1)
                if entry['to_session'] == pending['session'] and entry['round_nonce'] == pending['nonce']
                and approval_binding.canonical(entry['page']) == approval_binding.canonical(page)
                and entry['capture'] == pending['capture']), None)
            complete = resume_sequence is not None and approval_binding.continuation_ancestor_valid(
                ck._runs_dir(), saved, pending['session'], saved['session_id'])
        if complete:
            approval_binding.retire_used_recovery(ck._runs_dir(), key, secret, pending,
                resume_sequence=resume_sequence if action == 'resume' else None)


def _completed_execution_retry(ck: ModuleType, rctx: RepoContext, record: dict, args: argparse.Namespace,
                               value: object) -> bool:
    """A claimed, already-saved operation is a no-op, not fresh execution authority."""
    if (not isinstance(value, dict) or set(value) != {'write_paths'} or not isinstance(value['write_paths'], list)
            or not all(isinstance(path, str) for path in value['write_paths'])):
        return False
    secret = ck._secret(create=False)
    if secret is None:
        return False
    key = _round_key(rctx, args.minor)
    current_path = approval_binding.pending_path(ck._runs_dir(), key)
    current = approval_binding._read_pending(current_path, secret) if current_path.exists() else None
    history = execution_permission_history(ck, record, capture=True)
    for pending in approval_binding.used_recovery_rounds(ck._runs_dir(), key, secret):
        page = pending['page']
        if (pending.get('action') != _EXECUTION_ACTION or page.get('member') != args.member
                or sorted(value['write_paths']) != page.get('write_paths')
                or (current is not None and current['nonce'] != pending['nonce'])
                or not approval_binding.consumed_capture_valid(ck._runs_dir(), pending.get('capture'), pending['rendered_at'])):
            continue
        if (pending.get('session') != record['session_id'] and not approval_binding.continuation_ancestor_valid(
                ck._runs_dir(), record, pending.get('session'), record['session_id'])):
            continue
        if any(entry['accepted']['round_nonce'] == pending['nonce']
               and approval_binding.canonical(entry['page']) == approval_binding.canonical(page) for entry in history):
            _finish_owner_recovery(ck, rctx, args.minor, record['session_id'], _EXECUTION_ACTION, member=args.member)
            return True
    return False


def _mode_stop_plan(ck: ModuleType, ctx: object, args: argparse.Namespace, record: dict, action: str) -> int | None:
    """The plan-scope repair actions: print the mode's stop and return the blocked exit, else keep the captured flow."""
    try:
        pending = approval_binding.pending_path(ck._runs_dir(), ck._round_key(ctx)).exists()
        kind, _decision, _mode = approval_binding.route_by_mode(
            action, record, session=args.session, runs=ck._runs_dir(), text=getattr(args, "text", None),
            pending_exists=pending, facts=_STOP_ONLY_FACTS[action])
    except Exception:  # noqa: BLE001 - fail closed: the captured flow asks
        return None
    if kind != "stop":
        return None
    for line in approval_binding.stop_lines(
        "action", action, "This mode never re-binds or closes a signed run for you, and it never asks.",
        f"python ~/.nexus-hub/scripts/check_plan_completion.py record render {args.plan} --action {action} "
        f"--session {args.session}  (or run: nexus-hub settings set approvals manual)",
    ):
        print(line)
    return ck.EXIT_BLOCKED


def _mode_create_stop(ck: ModuleType, rctx: RepoContext, token: str, args: argparse.Namespace, spec: dict) -> int | None:
    """Print the mode's stop for a minor create and return the blocked exit; None keeps the captured flow.

    A minor run must carry `archive-minor` and `minor-close-pr`, both above the catalog baseline, so the
    `baseline-limits-only` condition never holds and a minor create never proceeds without a captured answer.
    """
    try:
        pending = approval_binding.pending_path(ck._runs_dir(), _round_key(rctx, token)).exists()
        baseline = approval_binding.baseline_limits_only([str(c.get("class")) for c in spec["classes"]])
        if spec.get("autonomy"):
            baseline = False
        kind, _decision, _mode = approval_binding.route_by_mode(
            "create", {}, session=args.session, runs=ck._runs_dir(), pending_exists=pending,
            facts={"baseline-limits-only": baseline}, has_record=False)
    except Exception:  # noqa: BLE001 - fail closed: the captured flow asks
        return None
    if kind != "stop":
        return None
    for line in approval_binding.stop_lines(
        "action", "create", "Full-auto starts a run only with the baseline limits, and a minor run always asks for more.",
        f"python ~/.nexus-hub/scripts/check_plan_completion.py record render --minor {token} --action create "
        f"--session {args.session}  (or run: nexus-hub settings set approvals manual)",
    ):
        print(line)
    return ck.EXIT_BLOCKED


@minor_creator
def cmd_record_create(ck: ModuleType, args: argparse.Namespace) -> int:
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    spec = minor_spec(ck, args.approvals)
    routed = _mode_create_stop(ck, rctx, token, args, spec)
    if routed is not None:
        return routed
    found = _membership_or_exit(ck, rctx, token, spec)
    if isinstance(found, int):
        return found
    membership, repo = found
    page = create_page(ck, rctx, token, spec, membership, repo)
    consumed = _consume(ck, rctx, token, "create", page, args.session)
    if isinstance(consumed, int):
        return consumed
    pending, session = consumed
    pushed = rctx.url_repo(rctx.push_remote_url)
    if not pushed or pushed.lower() != str(page["repo"]).lower():
        return ck._refused("push-remote-outside-approval")
    paste = approval_binding.pasted(pending)
    members = [member_entry(ck, spec, plan) for plan in membership.members]
    for member in members:
        member["approvals"]["classes"] = [{**c, "text": paste} for c in member["approvals"]["classes"]]
    _, minor_classes = _split_classes(ck, spec)
    record = {
        "schema": ck.SCHEMA_MINOR,
        "scope": "minor",
        "minor": token,
        "repo_root": str(rctx.root),
        "remote_url": rctx.remote_url,
        "repo": page["repo"],
        "session_id": session,
        "worktree": str(rctx.root),
        "start_head": page["head"],
        "nonce": pending["nonce"],
        "created": ck._now(),
        "members": members,
        "excluded": page["excluded"],
        "approvals": {
            "remote_url": rctx.remote_url,
            "push_remote_url": rctx.push_remote_url,
            "repo": page["repo"],
            "target_branch": page["branches"]["target"],
            "classes": [{**c, "text": paste} for c in minor_classes],
            "spend_caps": page["spend_caps"],
            "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
            "authorization_context": pending.get('capture'),
            "autonomy_policy": page.get('autonomy'),
            # The mode in force when the run was approved: a later weaker mode waits for the next run.
            "approval_mode": approval_binding.mode_snapshot(),
        },
        "blockers": [],
        "pause": None,
        "completed": None,
    }
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=True) or b"")
    ck._write_record(rctx.scoped_record_path("minor:" + token), record)
    print(f"RECORDED minor {token} nonce={record['nonce']}")
    return 0


def _record_for_action(ck: ModuleType, rctx: RepoContext, token: str, action: str, session: str) -> dict | int:
    """The verified record an answer, pause or resume applies to.

    A resume may adopt a record bound to another session (the cross-session
    resume); a pause applies only in the record's own session. A completed
    record cannot be resumed, so its blocker answer may come from any session.
    """
    state = load_minor(ck, rctx, token, None if session == "auto" else session, accept_completed=action == "answer", minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    record = state.record or (state.other_session if action == "resume" else None)
    if record is None and action == "answer" and (state.other_session or {}).get("completed"):
        record = state.other_session
    if record is not None:
        return record
    if state.forced and state.forced[1] == ck.EXIT_BLOCKED:
        return ck._blocked(state.forced[0].removeprefix("BLOCKED: "))
    for notice in state.notices:
        print(f"notice: {notice}", file=sys.stderr)
    print("no minor run record for this scope and session", file=sys.stderr)
    return ck.EXIT_MALFORMED


@minor_writer
def cmd_record_answer(ck: ModuleType, args: argparse.Namespace) -> int:
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    record = _record_for_action(ck, rctx, token, "answer", args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, rctx, token, args, record, "answer")
    if routed is not None:
        return routed
    page = answer_page(ck, token, record, args.blocker, getattr(args, "member", None), rctx, getattr(args, "conditional_outcome", None))
    selected = record['blockers'][args.blocker]
    if (any(binding.get('blocker') == args.blocker for binding in record.get('approvals', {}).get('condition_probe_bindings', []))
            or any(scope['request']['repair']['blocker'] == args.blocker for scope in historical_supplements(record))):
        return ck._blocked('bound-condition-requires-fresh-probe')
    supplement = None
    if selected.get('approval_class') == 'gap-migration' and (selected.get('request') or {}).get('kind') == HISTORICAL_SCOPE:
        try:
            supplement = historical_scope_request(ck, rctx, record, selected['request'])
        except (OSError, ValueError, TypeError, KeyError):
            return ck._blocked('supplemental-scope-invalid')
    # `completed` is signed and ends the record's authority, so an answer grants
    # nothing new; the paste must still be captured in the answering session.
    owner = None if record.get("completed") else str(record.get("session_id") or "")
    consumed = _consume(ck, rctx, token, "answer", page, args.session, owner, text=args.text)
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    record["blockers"][args.blocker].update(
        open=False, answered=ck._now(), answer_text=approval_binding.pasted(pending),
    )
    # Ordinary blockers stay unsigned. This narrowly captured disposition is
    # effective only inside the existing signed member approval payload.
    if "conditional_outcome" in pending["page"]:
        own = next(m for m in record["members"] if m["version"] == page["blocker"]["version"])
        own.setdefault("approvals", {})["conditional_outcome"] = ck.conditional_capture(pending)
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    if supplement is not None:
        supplement.update(run_nonce=record['nonce'],
            scope_id=hashlib.sha256(approval_binding.canonical(supplement['request'])).hexdigest(),
            capture={'origin': 'native-answer', 'page_sha256': hashlib.sha256(approval_binding.canonical(pending['page'])).hexdigest(),
                     'prompt_sha256': approval_binding.digest(approval_binding.pasted(pending))})
        record['approvals'].setdefault('supplemental_gap_migrations', []).append(supplement)
        record['approvals_hmac'] = ck._sign(record, ck._secret(create=False) or b'')
    if approval_binding.retain_transcript_decision(record, pending):
        record['approvals_hmac'] = _sign(ck, record, ck._secret(create=False) or b'')
    ck._write_record(record_file(ck, rctx, token), record)
    print(f"ANSWERED blocker {args.blocker} minor {token}")
    return 0


def _mode_route_minor(ck: ModuleType, rctx: RepoContext, token: str, args: argparse.Namespace, record: dict, action: str,
                      apply: Callable[[dict, dict, object, str], str] | None = None) -> int | None:
    """Follow the approval mode for a minor pause or resume; None continues with the captured-answer flow."""
    if apply is None and action not in ('pause', 'resume'):
        return None
    try:
        pending = approval_binding.pending_path(ck._runs_dir(), _round_key(rctx, token)).exists()
        kind, decision, mode = approval_binding.route_by_mode(
            action, record, session=args.session, runs=ck._runs_dir(), text=getattr(args, 'text', None), pending_exists=pending)
    except Exception:  # noqa: BLE001 - fail closed
        return None
    if kind == 'stop':
        for line in approval_binding.stop_lines(
            'action', action, 'A pause you recorded is only undone by you, and this mode never asks.',
            f'python ~/.nexus-hub/scripts/check_plan_completion.py record render --minor {token} --action {action} --session {args.session}'
            '  (or run: nexus-hub settings set approvals manual)',
        ):
            print(line)
        return ck.EXIT_BLOCKED
    if kind != 'proceed':
        return None
    at = ck._now()
    previous = str(record.get('session_id') or '')
    if action == 'pause':
        approval_binding.record_mode_authorization(record, 'pause', decision, mode, at=at)
        record['pause'] = {'at': at, 'origin': 'mode-authorized'}
    elif apply is not None:
        message = apply(record, decision, mode, at)
        grant = None
        if isinstance(message, tuple):
            message, grant = message
    else:
        approval_binding.record_mode_authorization(record, 'resume', decision, mode, at=at, from_session=previous, to_session=args.session)
        record['pause'] = None
        record['session_id'] = args.session
    record['approvals_hmac'] = _sign(ck, record, ck._secret(create=False) or b'')
    active = ck._MINOR_LEASE.get() if apply is not None and grant else None
    if active is not None:
        active[grant[0]] = grant[1]
    try:
        ck._write_record(record_file(ck, rctx, token), record)
    finally:
        if active is not None:
            active.pop(grant[0], None)
    if apply is not None:
        print(f"{message} ({decision.mode} mode)")
        return 0
    print(f"PAUSED minor {token} ({decision.mode} mode)" if action == 'pause' else f"RESUMED minor {token} session bound ({decision.mode} mode)")
    return 0


# The proceed rows of these actions depend on a condition the checker cannot prove today (the evidence behind a
# blocker answer, the approved write paths, the approved plan's literal actions). Each fact is left unevaluated,
# so the table falls to its `otherwise` row: ask in auto, stop in full-auto, and ask for every unconditional row.
_STOP_ONLY_FACTS = {
    "answer": {},
    "supplement-scope": {"paths-within-approved-write-paths": None},
    "permit-outputs": {"paths-within-approved-write-paths": None},
    "amend-minor": {"named-in-approved-plan": None},
    "permit-member-execution-paths": {"named-in-approved-plan": None},
    "permit-member-paths": {"paths-within-approved-write-paths": None},
    "reconcile-member-checkpoint": {"paths-within-approved-write-paths": None},
    "defer-t027-unmeasured": {},
    "supplement-v415-authority": {},
    "amend-plan": {},
    "resolve-legacy-blocker": {},
}


def _mode_stop_route(ck: ModuleType, rctx: RepoContext, token: str, args: argparse.Namespace, record: dict,
                     action: str) -> int | None:
    """Print the mode's stop and return the blocked exit; None keeps the captured-answer flow unchanged."""
    try:
        category = None
        if action == "answer":
            category = record["blockers"][args.blocker]["category"]
        pending = approval_binding.pending_path(ck._runs_dir(), _round_key(rctx, token)).exists()
        kind, _decision, _mode = approval_binding.route_by_mode(
            action, record, session=args.session, runs=ck._runs_dir(), text=getattr(args, "text", None),
            pending_exists=pending, facts=_STOP_ONLY_FACTS[action], category=category)
    except Exception:  # noqa: BLE001 - fail closed: the captured flow asks
        return None
    if kind != "stop":
        return None
    for line in approval_binding.stop_lines(
        "action", action, "This mode cannot confirm what this action needs, and it never asks.",
        f"python ~/.nexus-hub/scripts/check_plan_completion.py record render --minor {token} --action {action} "
        f"--session {args.session}  (or run: nexus-hub settings set approvals manual)",
    ):
        print(line)
    return ck.EXIT_BLOCKED


@minor_writer
def cmd_record_action(ck: ModuleType, args: argparse.Namespace, action: str) -> int:
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    record = _record_for_action(ck, rctx, token, action, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_route_minor(ck, rctx, token, args, record, action)
    if routed is not None:
        return routed
    page = action_page(token, action, str(record.get("nonce", "")))
    if action == 'resume':
        secret = ck._secret(create=False)
        key = _round_key(rctx, token)
        current_path = approval_binding.pending_path(ck._runs_dir(), key)
        current = approval_binding._read_pending(current_path, secret) if current_path.exists() and secret else None
        target_session = record['session_id'] if args.session == 'auto' else args.session
        rows = approval_binding.used_recovery_rounds(ck._runs_dir(), key, secret) if secret else []
        claimed = next((prior for prior in rows if prior.get('action') == 'resume'
            and prior['page'] == page and prior['session'] == target_session
            and approval_binding.consumed_capture_valid(ck._runs_dir(), prior.get('capture'), prior['rendered_at'])), None)
        # A newer failed resume must never be masked by an older completed resume.
        if claimed is not None:
            if ((current is None or current['nonce'] == claimed['nonce'])
                    and approval_binding.continuation_ancestor_valid(ck._runs_dir(), record, target_session, record['session_id'])
                    and any(entry['to_session'] == target_session and entry['round_nonce'] == claimed['nonce']
                        and approval_binding.canonical(entry['page']) == approval_binding.canonical(page)
                        and entry['capture'] == claimed['capture'] for entry in record.get('continuations', []))):
                _finish_owner_recovery(ck, rctx, token, record['session_id'], 'resume')
                print(f"RESUMED minor {token} original capture already persisted; current owner and any later pause are unchanged")
                return 0
        elif current is None:
            completed = approval_binding.completed_resume_pointer(ck._runs_dir(), key, secret) if secret else None
            if (completed is not None and completed['session'] == target_session
                    and completed['record_nonce'] == record['nonce']
                    and approval_binding.continuation_ancestor_valid(ck._runs_dir(), record, target_session, record['session_id'])):
                entry = next((entry for index, entry in enumerate(record.get('continuations', []), 1)
                    if index == completed['sequence'] and entry['to_session'] == target_session
                    and entry['round_nonce'] == completed['round_nonce']
                    and hashlib.sha256(approval_binding.canonical(entry['page'])).hexdigest() == completed['page_sha256']
                    and hashlib.sha256(approval_binding.canonical(entry['capture'])).hexdigest() == completed['capture_sha256']), None)
                if entry is not None:
                    print(f"RESUMED minor {token} original capture already persisted; current owner and any later pause are unchanged")
                    return 0
    # A pause lands in the record's own session; a resume is the one-line paste
    # that carries the record into the session where it was captured.
    required = str(record.get("session_id") or "") if action == "pause" else None
    consumed = _consume(ck, rctx, token, action, page, args.session, required, text=args.text,
                        recovery_record=record if action == 'resume' else None)
    if isinstance(consumed, int):
        return consumed
    pending, session = consumed
    if action == "pause":
        record["pause"] = {"at": ck._now(), "text_sha256": pending["paste_digests"][0]}
        if approval_binding.retain_transcript_decision(record, pending):
            record['approvals_hmac'] = _sign(ck, record, ck._secret(create=False) or b'')
        ck._write_record(record_file(ck, rctx, token), record)
        print(f"PAUSED minor {token}")
        return 0
    record["pause"] = None
    if not approval_binding.consumed_capture_valid(ck._runs_dir(), pending.get('capture'), pending['rendered_at']):
        return ck._refused('approval-not-captured')
    approval_binding.append_continuation(record, pending, session, retain_hook=True)
    record["session_id"] = session  # signed, so the record is re-signed below
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    ck._write_record(record_file(ck, rctx, token), record)
    _finish_owner_recovery(ck, rctx, token, session, 'resume')
    print(f"RESUMED minor {token} session bound")
    return 0


# Classes a running minor record may gain by one genuine decision of its own (completion
# contract, "Member archive"); every other class is fixed at `record create`.
ADDABLE_CLASSES = ("archive-member",)

# This reviewed disposition names one unperformed trial, not a general task waiver.
AUTHORITY_BRIDGE_PROTOCOL = 1
AUTHORITY_BRIDGE_ACTION = "supplement-v415-authority"
T027_LIVE_KIND = ".9-t027-live-comparison"
_T027_LIVE_KEYS = {"usd_total", "spawn_total", "reviewed_head", "ledger_commitment"}
AUTHORITY_BRIDGE_KINDS = {T027_LIVE_KIND, ".6-release-notes", ".6-repo-description", ".9-t027-budget", "maintenance-bootstrap-publication"}
AUTHORITY_BRIDGE_FIELDS = ("v415_authority_format", "v415_authority_receipts", "v415_publication_operations")
AUTHORITY_BRIDGE_BRANCH = "fix/v415-integration-20261126"
AUTHORITY_BRIDGE_HOST_OPERATIONS = frozenset({"push", "pr-create", "repo-description", "green-merge"})
AUTHORITY_BRIDGE_OPERATIONS = {
    ".6-release-notes": ("prepare-release-notes", "release-notes"), ".6-repo-description": ("repo-description",),
    T027_LIVE_KIND: ("run-t027-comparison",),
    ".9-t027-budget": ("t027-budget",), "maintenance-bootstrap-publication": ("push", "pr-create", "green-merge"),
}
_BRIDGE_PAGE_FIELDS = {"action", "scope", "kind", "payload", "payload_sha256", "record_nonce", "record_sha256",
                       "repo", "push_remote_url", "controller", "owner_session", "head", "member", "identity",
                       "sequence", "previous_history_sha256", "original_authority_sha256"}


def authority_bridge_payload(raw: str) -> dict:
    """Fixed bounded declarations, with no arbitrary approval class or override."""
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > 32768:
        raise MinorMalformed("bridge-payload-too-large")
    value = _execution_json(raw)
    if (not isinstance(value, dict) or set(value) != {"kind", "payload"}
            or not isinstance(value["kind"], str) or value["kind"] not in AUTHORITY_BRIDGE_KINDS
            or not isinstance(value["payload"], dict)):
        raise MinorMalformed("bridge-outside-fixed-kinds")
    kind, payload = value["kind"], value["payload"]
    fields = {".6-release-notes": {"notes"}, ".6-repo-description": {"expected", "value"},
              T027_LIVE_KIND: _T027_LIVE_KEYS, ".9-t027-budget": {"usd_total", "spawn_total"},
              "maintenance-bootstrap-publication": {"head", "write_paths", "pr_title", "pr_body"}}[kind]
    if set(payload) != fields:
        raise MinorMalformed("bridge-payload-fields")
    for key in ("notes", "expected", "value", "pr_title", "pr_body"):
        if key not in payload:
            continue
        text = payload[key]
        if (not isinstance(text, str) or (key not in {"expected", "pr_body"} and not text)
                or len(text.encode("utf-8")) > (16384 if key in {"notes", "pr_body"} else 1024)
                or any(ord(char) < 32 and not (key in {"notes", "pr_body"} and char in "\n\t") or ord(char) == 127 for char in text)):
            raise MinorMalformed("bridge-invalid-text")
    if kind in (".9-t027-budget", T027_LIVE_KIND) and (type(payload["usd_total"]) not in (int, float)
            or payload["usd_total"] != 10 or type(payload["spawn_total"]) is not int or payload["spawn_total"] != 6):
        raise MinorMalformed("bridge-budget-is-only-ten-usd-six-total-spawns")
    if kind == T027_LIVE_KIND and (not isinstance(payload["reviewed_head"], str) or not re.fullmatch(r"[0-9a-f]{40}", payload["reviewed_head"])):
        raise MinorMalformed("bridge-t027-reviewed-head-required")
    if kind == T027_LIVE_KIND and not re.fullmatch(r"[0-9a-f]{64}", str(payload["ledger_commitment"])):
        raise MinorMalformed("bridge-t027-ledger-enrollment-required")
    if kind == "maintenance-bootstrap-publication":
        paths = payload["write_paths"]
        if (not isinstance(payload["head"], str) or re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", payload["head"]) is None
                or not isinstance(paths, list) or not 1 <= len(paths) <= 128 or not all(isinstance(path, str) for path in paths)
                or len({path.casefold() for path in paths}) != len(paths)):
            raise MinorMalformed("bridge-publication-scope")
        try:
            approval_binding.validate_policy({"planned_actions": [{"class": "ask-first:publication", "paths": paths}]})
        except ValueError as exc:
            raise MinorMalformed("bridge-publication-paths") from exc
    return value


def _bridge_read_bytes(path: Path, *, expected_identity: tuple[int, int] | None = None, max_bytes: int = 32768) -> bytes:
    if type(max_bytes) is not int or not 1 <= max_bytes <= 16 * 1024 * 1024:
        raise MinorMalformed("bridge-input-limit-invalid")
    if (any(ord(char) < 32 for char in str(path)) or path.resolve() != path.absolute()
            or any(item.is_symlink() for item in (path, *path.parents))):
        raise MinorMalformed("bridge-input-must-be-a-bounded-ordinary-file")
    before = path.lstat()
    def ordinary(info):
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= max_bytes
                and not getattr(info, "st_file_attributes", 0) & 1024)
    def identity(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    if not ordinary(before):
        raise MinorMalformed("bridge-input-must-be-a-bounded-ordinary-file")
    with path.open("rb") as handle:
        opened = os.fstat(handle.fileno())
        if expected_identity is not None and (opened.st_dev, opened.st_ino) != expected_identity:
            raise MinorMalformed("bridge-input-opened-identity-changed")
        if not ordinary(opened) or identity(opened) != identity(before):
            raise MinorMalformed("bridge-input-identity-changed")
        raw = handle.read(max_bytes + 1)
        if (len(raw) > max_bytes or identity(os.fstat(handle.fileno())) != identity(opened)
                or identity(path.lstat()) != identity(opened) or path.resolve() != path.absolute()):
            raise MinorMalformed("bridge-input-changed-or-too-large")
    return raw


def _bridge_input(filename: str) -> dict:
    return authority_bridge_payload(_bridge_read_bytes(Path(filename)).decode("utf-8"))


def _bridge_member(ck: ModuleType, record: dict, kind: str) -> dict:
    version = BRIDGE_BUDGET_VERSION if kind in (".9-t027-budget", T027_LIVE_KIND) else BRIDGE_NOTES_VERSION
    member = next((item for item in effective_members(ck, record) if item.get("version") == version), None)
    rules = declared_for_member(member) if member else None
    if (record.get("scope") != "minor" or record.get("minor") != "v4.15"
            or record.get("repo") != "bendourthe/Nexus-Hub" or rules is None or member.get("target_branch") != "develop"
            or member.get("release_version") != version or member.get("tag") != version):
        raise MinorMalformed("bridge-member-outside-fixed-declaration")
    return member


def _bridge_identity(member: dict) -> dict:
    archived = member.get("archived") or {}
    return {"version": member["version"], "plan_path": archived.get("from") or member["plan_path"],
            "plan_sha256": archived.get("original_sha256") or member["plan_sha256"],
            **{name: member[name] for name in ("source_branch", "target_branch", "release_version", "tag")}}


def _bridge_route(ck: ModuleType, ctx: RepoContext, record: dict, member: dict, *, publication: bool = False) -> bool:
    view = ck.project(record, member["version"])
    if publication:
        view = {**view, "approvals": {**view["approvals"], "source_branch": AUTHORITY_BRIDGE_BRANCH}}
    return ck._approved_remote_status(ctx, view) == "met"


def _bridge_publication_actor(ck: ModuleType, ctx: RepoContext, head: str, expected: dict | None = None):
    """Resolve the separately registered maintenance actor without rebinding its controller."""
    listing = ctx._git_out("worktree", "list", "--porcelain", "-z")
    roots = []
    for block in listing.split("\0\0"):
        fields = dict(line.split(" ", 1) for line in block.split("\0") if " " in line)
        if fields.get("branch") == "refs/heads/" + AUTHORITY_BRIDGE_BRANCH and fields.get("HEAD") == head:
            roots.append(fields.get("worktree"))
    if len(roots) != 1 or not isinstance(roots[0], str):
        raise MinorMalformed("bridge-exact-registered-source-required")
    path = Path(roots[0])
    if (not path.is_absolute() or path.resolve() != path or any(item.is_symlink() for item in (path, *path.parents))
            or _common_dir(ctx, path) != _common_dir(ctx, ctx.root)):
        raise MinorMalformed("bridge-source-controller-repository-mismatch")
    actor = ck.RepoContext(path, ctx.budget)
    if (actor._git_out("rev-parse", "HEAD") != head
            or actor._git_out("symbolic-ref", "--quiet", "--short", "HEAD") != AUTHORITY_BRIDGE_BRANCH
            or actor._git_out("status", "--porcelain", "--untracked-files=all") or not v415_index_flags_visible(actor)):
        raise MinorMalformed("bridge-source-not-exact-and-clean")
    identity = {"worktree": str(path), "git_common_dir": _common_dir(ctx, path),
                "branch": AUTHORITY_BRIDGE_BRANCH, "head": head, "tree": actor._git_out("rev-parse", head + "^{tree}")}
    if expected is not None and identity != expected:
        raise MinorMalformed("bridge-publication-actor-changed")
    return actor, identity


def _bridge_recovery_digest(record: dict) -> str:
    core = json.loads(approval_binding.canonical(record))
    for field in ('session_id', 'continuation_format', 'continuations', 'pause', 'implementation_controller', 'approvals_hmac'):
        core.pop(field, None)
    core.get('approvals', {}).pop('transcript_decisions', None)
    return _amendment_digest(core)


def authority_bridge_page(ck: ModuleType, ctx: RepoContext, record: dict, value: dict) -> dict:
    if any(getattr(module, "AUTHORITY_BRIDGE_PROTOCOL", None) != 1 for module in (ck, approval_binding, approval_page)):
        raise ck.MinorConflict("bridge-consumer-incompatible")
    value = authority_bridge_payload(approval_binding.canonical(value).decode("utf-8"))
    kind, payload = value["kind"], value["payload"]
    member = _bridge_member(ck, record, kind)
    history = authority_bridge_history(ck, ctx, record)
    if any(entry["page"]["kind"] == kind and (kind != "maintenance-bootstrap-publication" or entry["page"]["payload"]["head"] == payload["head"]) for entry in history):
        raise MinorMalformed("bridge-kind-already-captured")
    if (not isinstance(record, ck.MinorSnapshot) or not _controller_valid(ctx, record)
            or hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256
            or not _bridge_route(ck, ctx, record, member, publication=kind == "maintenance-bootstrap-publication")):
        raise MinorMalformed("bridge-current-controller-or-route-unverified")
    current = approval_binding.current_host_context(ck._runs_dir(), record, ck._host_cwds(ctx), historical_cwds=ck.historical_host_cwds(record), deadline=ctx.budget.deadline)
    if not approval_binding.full_access_authorization(record, current):
        raise MinorMalformed("bridge-current-owner-unverified")
    bound = dict(payload)
    if kind == ".6-release-notes":
        bound.update(version=BRIDGE_NOTES_VERSION, notes_sha256=hashlib.sha256(payload["notes"].encode("utf-8")).hexdigest())
    elif kind == ".6-repo-description":
        observed = ck._gh_json(ctx, record["repo"], "repo", "view", "--json", "description")
        if not isinstance(observed, dict) or (observed.get("description") or "") != payload["expected"]:
            raise MinorMalformed("bridge-description-precondition-unverified")
        bound.update(field="description", value_sha256=hashlib.sha256(payload["value"].encode("utf-8")).hexdigest())
    elif kind in (".9-t027-budget", T027_LIVE_KIND):
        plan = _t027_blob(ctx, "HEAD", member["plan_path"])
        task = ck._conditional_blocks(plan).get("T027", "")
        if ck.plan_hash_text(plan) != member["plan_sha256"] or not task:
            raise MinorMalformed("bridge-t027-original-method-unverified")
        bound.update(task="T027", task_sha256=_t027_hash(task))
        if kind == T027_LIVE_KIND:
            integration = _bridge_api(ck, ctx, record, "/git/ref/heads/develop")
            obj = integration.get("object") if isinstance(integration, dict) else None
            if (not isinstance(obj, dict) or integration.get("ref") != "refs/heads/develop"
                    or obj.get("type") != "commit" or obj.get("sha") != payload["reviewed_head"]):
                raise MinorMalformed("bridge-t027-review-not-integrated")
        else:
            bound.update(execution_authorized=False, claude_sessions="prohibited",
                         billing_enforcement="unavailable", codex_substitute=False)
    else:
        head = payload["head"]
        actor, actor_identity = _bridge_publication_actor(ck, ctx, head)
        branch = AUTHORITY_BRIDGE_BRANCH
        integration = _integration_ref(ctx, "develop")
        base = ctx._git_out("rev-parse", integration) if integration else ""
        if (not base or _ancestor(actor, base, head) != "met"
                or not _bridge_route(ck, actor, record, member, publication=True)):
            raise MinorMalformed("bridge-publication-source-not-exact-and-clean")
        rows = _checkpoint_rows(actor, base, head)
        if not rows or [row[0] for row in rows] != sorted(payload["write_paths"]):
            raise MinorMalformed("bridge-publication-manifest-not-exact")
        bound.update(source_branch=branch, target_branch="develop", remote="origin", base=base, actor=actor_identity,
                     tree=actor_identity["tree"], contribution=rows,
                     operations=["push", "pr-create", "green-merge"], dispatch_allowance=1)
    return {"action": AUTHORITY_BRIDGE_ACTION, "scope": {"kind": "minor", "minor": "v4.15"},
            "kind": kind, "payload": bound, "payload_sha256": _amendment_digest(bound),
            "record_nonce": record["nonce"], "record_sha256": record.loaded_sha256, "repo": record["repo"],
            "push_remote_url": record["approvals"]["push_remote_url"], "owner_session": record["session_id"],
            "controller": record.get("implementation_controller") or {"repo_root": record["repo_root"]},
            "head": ctx._git_out("rev-parse", "HEAD"), "member": member["version"], "identity": _bridge_identity(member),
            "sequence": len(history) + 1, "previous_history_sha256": _amendment_digest(history),
            "original_authority_sha256": _bridge_recovery_digest(record)}


def _bridge_capture_valid(ck: ModuleType, ctx: RepoContext, record: dict, page: dict, accepted: dict) -> bool:
    # Initial worker admission enriches the same legacy controller identity; it
    # is not a transfer. All other transitions retain the shared lineage rules.
    binding = record.get("implementation_controller")
    capture_record = record
    try:
        key = ck.record_key(Path(record["repo_root"]), record["repo"].lower(), "minor:v4.15")
        _controller_metadata(ck, record, Path(ck._runs_dir()) / (key + ".json"))
    except (ck.MinorConflict, KeyError, TypeError, ValueError, OSError):
        return False
    if (page.get("controller") == {"repo_root": record.get("repo_root")}
            and isinstance(binding, dict) and set(binding) == {"repo_root", "git_common_dir"}
            and binding["repo_root"] == record.get("repo_root")
            and binding["git_common_dir"] == _common_dir(ctx, ctx.root)):
        capture_record = dict(record)
        capture_record.pop("implementation_controller")
    return _v415_capture_valid(ck, capture_record, page, accepted, AUTHORITY_BRIDGE_ACTION, verify_capture=True)


def authority_bridge_history(ck: ModuleType, ctx: RepoContext, record: dict) -> list[dict]:
    present = [field in record for field in AUTHORITY_BRIDGE_FIELDS]
    if not any(present):
        return []
    if (not all(present) or type(record[AUTHORITY_BRIDGE_FIELDS[0]]) is not int or record[AUTHORITY_BRIDGE_FIELDS[0]] != 1
            or not isinstance(record[AUTHORITY_BRIDGE_FIELDS[1]], list) or not 1 <= len(record[AUTHORITY_BRIDGE_FIELDS[1]]) <= 16
            or not isinstance(record[AUTHORITY_BRIDGE_FIELDS[2]], list)):
        raise MinorMalformed("bridge-protocol-invalid")
    history, seen = [], set()
    for sequence, entry in enumerate(record[AUTHORITY_BRIDGE_FIELDS[1]], 1):
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            raise MinorMalformed("bridge-receipt-invalid")
        page = entry["page"]
        if (not isinstance(page, dict) or set(page) != _BRIDGE_PAGE_FIELDS or page.get("action") != AUTHORITY_BRIDGE_ACTION
                or not isinstance(entry["accepted"], dict) or not isinstance(page.get("payload"), dict)
                or not isinstance(page.get("kind"), str) or page["kind"] not in AUTHORITY_BRIDGE_KINDS
                or page["scope"] != {"kind": "minor", "minor": "v4.15"}
                or page["record_nonce"] != record.get("nonce") or page["repo"] != record.get("repo")
                or page["push_remote_url"] != (record.get("approvals") or {}).get("push_remote_url")
                or type(page["sequence"]) is not int or page["sequence"] != sequence
                or page["previous_history_sha256"] != _amendment_digest(history)
                or page["payload_sha256"] != _amendment_digest(page["payload"])
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["original_authority_sha256"]))
                or page["identity"] != _bridge_identity(_bridge_member(ck, record, page["kind"]))
                or page["member"] != page["identity"]["version"]
                or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(page["head"]))
                or ck._parse_time(entry["accepted"].get("at")) is None
                or not _bridge_capture_valid(ck, ctx, record, page, entry["accepted"])
                or not approval_binding.continuation_ancestor_valid(ck._runs_dir(), record, page["owner_session"], record["session_id"])):
            raise MinorMalformed("bridge-receipt-provenance-invalid")
        kind, payload = page["kind"], page["payload"]
        identity = (kind, payload.get("head") if kind == "maintenance-bootstrap-publication" else None)
        if identity in seen:
            raise MinorMalformed("bridge-duplicate-fixed-grant")
        keys = {".6-release-notes": {"notes"}, ".6-repo-description": {"expected", "value"},
                T027_LIVE_KIND: _T027_LIVE_KEYS, ".9-t027-budget": {"usd_total", "spawn_total"},
                "maintenance-bootstrap-publication": {"head", "write_paths", "pr_title", "pr_body"}}[kind]
        authority_bridge_payload(approval_binding.canonical({"kind": kind, "payload": {key: payload[key] for key in keys}}).decode("utf-8"))
        expected_fields = {".6-release-notes": keys | {"version", "notes_sha256"},
                           ".6-repo-description": keys | {"field", "value_sha256"},
                           T027_LIVE_KIND: keys | {"task", "task_sha256"},
                           ".9-t027-budget": keys | {"task", "task_sha256", "execution_authorized", "claude_sessions", "billing_enforcement", "codex_substitute"},
                           "maintenance-bootstrap-publication": keys | {"source_branch", "target_branch", "remote", "base", "tree", "actor", "contribution", "operations", "dispatch_allowance"}}[kind]
        if set(payload) != expected_fields:
            raise MinorMalformed("bridge-payload-history-fields")
        if kind == ".6-release-notes" and (payload["version"] != BRIDGE_NOTES_VERSION or payload["notes_sha256"] != hashlib.sha256(payload["notes"].encode("utf-8")).hexdigest()):
            raise MinorMalformed("bridge-notes-history-invalid")
        if kind == ".6-repo-description" and (payload["field"] != "description" or payload["value_sha256"] != hashlib.sha256(payload["value"].encode("utf-8")).hexdigest()):
            raise MinorMalformed("bridge-description-history-invalid")
        if kind == T027_LIVE_KIND and (payload["task"] != "T027" or not re.fullmatch(r"[0-9a-f]{64}", str(payload["task_sha256"]))):
            raise MinorMalformed("bridge-live-budget-history-invalid")
        if kind == ".9-t027-budget" and (payload["task"] != "T027" or payload["execution_authorized"] is not False
                or payload["claude_sessions"] != "prohibited" or payload["billing_enforcement"] != "unavailable"
                or payload["codex_substitute"] is not False or not re.fullmatch(r"[0-9a-f]{64}", str(payload["task_sha256"]))):
            raise MinorMalformed("bridge-budget-history-invalid")
        if kind == "maintenance-bootstrap-publication" and (payload["source_branch"] != AUTHORITY_BRIDGE_BRANCH
                or payload["target_branch"] != "develop" or payload["remote"] != "origin"
                or payload["operations"] != ["push", "pr-create", "green-merge"]
                or type(payload["dispatch_allowance"]) is not int or payload["dispatch_allowance"] != 1
                or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(payload["tree"]))
                or not isinstance(payload["actor"], dict) or set(payload["actor"]) != {"worktree", "git_common_dir", "branch", "head", "tree"}
                or payload["actor"]["head"] != payload["head"] or payload["actor"]["tree"] != payload["tree"]
                or payload["actor"]["branch"] != AUTHORITY_BRIDGE_BRANCH
                or payload["actor"]["git_common_dir"] != _common_dir(ctx, ctx.root)
                or not isinstance(payload["actor"]["worktree"], str) or not Path(payload["actor"]["worktree"]).is_absolute()
                or _checkpoint_rows(ctx, payload["base"], payload["head"]) != payload["contribution"]):
            raise MinorMalformed("bridge-publication-history-invalid")
        history.append(entry)
        seen.add(identity)
    return history


def _bridge_accepted(ck: ModuleType, page: dict, pending: dict) -> dict:
    return {"page": page, "accepted": {"at": ck._now(), "page_sha256": _amendment_digest(page),
            "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
            "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
            "authorization_context": pending["capture"]}}


def _bridge_operation_id(entry: dict, operation: str) -> str:
    return _amendment_digest({"receipt_id": _amendment_digest(entry), "operation": operation,
                              "payload_sha256": entry["page"]["payload_sha256"]})


def authority_bridge_operation_history(ck: ModuleType, ctx: RepoContext, record: dict) -> dict[str, dict]:
    """Validate a finite append-only operation ledger, independent of current remote state."""
    receipts = {_amendment_digest(entry): entry for entry in authority_bridge_history(ck, ctx, record)}
    rows = record.get("v415_publication_operations", [])
    if not isinstance(rows, list) or len(rows) > 128:
        raise MinorMalformed("bridge-operation-history-invalid")
    prefix, states = [], {}
    fields = {"sequence", "previous_history_sha256", "receipt_id", "operation_id", "operation", "state", "owner_session",
              "at", "target", "command", "command_sha256", "evidence"}
    for sequence, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != fields or not isinstance(row.get("receipt_id"), str):
            raise MinorMalformed("bridge-operation-fields-invalid")
        entry = receipts.get(row["receipt_id"])
        operation = row["operation"]
        if (entry is None or not isinstance(operation, str)
                or operation not in {".6-release-notes": {"prepare-release-notes", "release-notes"}, ".6-repo-description": {"repo-description"},
                    T027_LIVE_KIND: set(), ".9-t027-budget": set(), "maintenance-bootstrap-publication": {"push", "pr-create", "green-merge"}}[entry["page"]["kind"]]
                or type(row["sequence"]) is not int or row["sequence"] != sequence
                or row["previous_history_sha256"] != _amendment_digest(prefix)
                or row["operation_id"] != _bridge_operation_id(entry, operation)
                or row["state"] not in {"ambiguous", "completed"} or ck._parse_time(row["at"]) is None
                or not isinstance(row["target"], dict) or not isinstance(row["evidence"], dict)
                or not isinstance(row["command"], list) or not row["command"] or len(row["command"]) > 32
                or not all(isinstance(arg, str) and arg and "\0" not in arg for arg in row["command"])
                or row["command_sha256"] != _amendment_digest(row["command"])
                or len(approval_binding.canonical(row)) > 65536
                or not approval_binding.continuation_ancestor_valid(ck._runs_dir(), record, row["owner_session"], record["session_id"])):
            raise MinorMalformed("bridge-operation-provenance-invalid")
        before = states.get(row["operation_id"])
        if before is None:
            if row["state"] != "ambiguous" or row["evidence"] != {"effect_observed": False, "reason": "reserved-before-dispatch"}:
                raise MinorMalformed("bridge-operation-requires-durable-reservation")
        elif (before["state"] == "completed" or row["target"] != before["target"] or row["command"] != before["command"]):
            raise MinorMalformed("bridge-operation-cannot-reset-or-retarget")
        if before is not None and (type(row["evidence"].get("effect_observed")) is not bool
                or (row["state"] == "completed") != row["evidence"]["effect_observed"]):
            raise MinorMalformed("bridge-operation-effect-proof-required")
        states[row["operation_id"]] = row
        prefix.append(row)
    return states


def _bridge_save_operation(ck: ModuleType, record: dict, entry: dict, operation: str, state: str,
                           target: dict, command: list[str], evidence: dict) -> dict:
    rows = record["v415_publication_operations"]
    event = {"sequence": len(rows) + 1, "previous_history_sha256": _amendment_digest(rows),
             "receipt_id": _amendment_digest(entry), "operation_id": _bridge_operation_id(entry, operation),
             "operation": operation, "state": state, "owner_session": record["session_id"], "at": ck._now(),
             "target": target, "command": command, "command_sha256": _amendment_digest(command), "evidence": evidence}
    rows.append(event)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["bridge_operation_append"] = _amendment_digest(event)
    try:
        ck._write_record(record.record_path, record)
    finally:
        active.pop("bridge_operation_append", None)
    return event


def _bridge_api(ck: ModuleType, ctx: RepoContext, record: dict, suffix: str):
    """Fixed native callers construct the endpoint; callers supply no URL or method."""
    if not ctx.gh or record.get("repo") != "bendourthe/Nexus-Hub":
        return None
    rc, raw = ctx.run([ctx.gh, "api", "repos/" + record["repo"] + suffix,
                       "-H", "Accept: application/vnd.github+json", "-H", "X-GitHub-Api-Version: 2026-03-10"], cwd=ctx.root)
    if rc or len(raw.encode("utf-8")) > 1_048_576:
        return None
    try:
        return _execution_json(raw)
    except MinorMalformed:
        return None


def _bridge_prs(ck: ModuleType, ctx: RepoContext, record: dict, payload: dict) -> list[dict]:
    rows = ck._gh_json(ctx, record["repo"], "pr", "list", "--state", "all", "--head", payload["source_branch"],
                      "--base", "develop", "--json", "number,url,state,headRefName,headRefOid,baseRefName")
    if not isinstance(rows, list) or len(rows) > 64:
        raise ObservationUnavailable("bridge-pr-observation-unavailable")
    matches = []
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("number")) is not int or row["number"] <= 0
                or row.get("headRefName") != payload["source_branch"] or row.get("baseRefName") != "develop"
                or row.get("url") != "https://github.com/" + record["repo"] + "/pull/" + str(row["number"])):
            raise MinorMalformed("bridge-unexpected-pull-request")
        if row.get("headRefOid") == payload["head"]:
            matches.append(row)
        elif row.get("state") != "MERGED" or not any(
                event.get("operation") == "pr-create" and event.get("state") == "completed"
                and event.get("evidence", {}).get("proof", {}).get("number") == row["number"]
                for event in record.get("v415_publication_operations", [])):
            raise MinorMalformed("bridge-unexpected-pull-request-head")
    if len(matches) > 1:
        raise MinorMalformed("bridge-ambiguous-pull-request")
    return matches


def _bridge_server_gate(ck: ModuleType, ctx: RepoContext, record: dict) -> dict:
    """Observe effective active rules, including ancestors; never assume unseen rules."""
    protection = _bridge_api(ck, ctx, record, "/branches/develop/protection")
    applicable = _bridge_api(ck, ctx, record, "/rules/branches/develop")
    if not isinstance(protection, dict) or not isinstance(applicable, list) or len(applicable) > 64:
        raise ObservationUnavailable("bridge-effective-server-rules-unverified")
    checks = protection.get("required_status_checks") or {}
    if (not isinstance(checks, dict) or checks.get("strict") is not True
            or not isinstance(protection.get("enforce_admins"), dict) or protection["enforce_admins"].get("enabled") is not True):
        raise MinorMalformed("bridge-strict-no-bypass-server-gate-required")
    review = protection.get("required_pull_request_reviews") or {}
    allowances = review.get("bypass_pull_request_allowances", {}) if isinstance(review, dict) else None
    if not isinstance(allowances, dict) or any(allowances.get(key) for key in ("users", "teams", "apps")):
        raise MinorMalformed("bridge-server-bypass-enforcement-unverified")
    required = {}
    def require_check(name, app):
        if (not isinstance(name, str) or not name or (app is not None and (type(app) is not int or app < -1 or app == 0))):
            raise MinorMalformed("bridge-required-check-app-invalid")
        previous = required.get(name)
        if previous not in (None, -1) and app not in (None, -1, previous):
            raise MinorMalformed("bridge-conflicting-required-check-apps")
        if name not in required or previous in (None, -1):
            required[name] = app
    for name in checks.get("contexts", []):
        if not isinstance(name, str) or not name:
            raise MinorMalformed("bridge-required-context-invalid")
        require_check(name, None)
    for check in checks.get("checks", []):
        if (not isinstance(check, dict) or not isinstance(check.get("context"), str) or not check["context"]
                or (check.get("app_id") is not None and type(check["app_id"]) is not int)):
            raise MinorMalformed("bridge-required-check-app-invalid")
        require_check(check["context"], check.get("app_id"))
    details = {}
    for rule in applicable:
        if not isinstance(rule, dict) or type(rule.get("ruleset_id")) is not int or rule["ruleset_id"] <= 0:
            raise MinorMalformed("bridge-effective-ruleset-unidentified")
        identity = rule["ruleset_id"]
        if identity not in details:
            detail = _bridge_api(ck, ctx, record, "/rulesets/" + str(identity) + "?includes_parents=true")
            if (not isinstance(detail, dict) or detail.get("id") != identity or detail.get("target") != "branch"
                    or detail.get("enforcement") != "active" or detail.get("bypass_actors") != []
                    or not isinstance(detail.get("rules"), list)):
                raise MinorMalformed("bridge-active-ruleset-no-bypass-unverified")
            details[identity] = detail
        if rule.get("type") == "required_status_checks":
            parameters = rule.get("parameters")
            if not isinstance(parameters, dict) or type(parameters.get("strict_required_status_checks_policy")) is not bool:
                raise MinorMalformed("bridge-ruleset-status-policy-unverified")
            for check in parameters.get("required_status_checks", []):
                if (not isinstance(check, dict) or not isinstance(check.get("context"), str) or not check["context"]
                        or (check.get("integration_id") is not None and type(check["integration_id"]) is not int)):
                    raise MinorMalformed("bridge-ruleset-check-invalid")
                require_check(check["context"], check.get("integration_id"))
    manifest = ck._required_contexts(ctx, "develop", record.get("start_head"))
    if manifest is not None:
        if not isinstance(manifest, list) or not all(isinstance(name, str) and name for name in manifest):
            raise MinorMalformed("bridge-required-manifest-invalid")
        for name in manifest:
            required.setdefault(name, None)
    if not required:
        raise MinorMalformed("bridge-nonempty-required-checks-unverified")
    return {"required": required, "protection_sha256": _amendment_digest(protection),
            "applicable_rules_sha256": _amendment_digest(applicable), "ruleset_details_sha256": _amendment_digest(details)}


def _bridge_checked_merge(ck: ModuleType, ctx: RepoContext, record: dict, payload: dict, number: int, *, entry: dict | None = None) -> dict:
    pr = _bridge_api(ck, ctx, record, "/pulls/" + str(number))
    if (not isinstance(pr, dict) or pr.get("number") != number or pr.get("state") != "open"
            or pr.get("merged") is not False or pr.get("draft") is not False or pr.get("mergeable") is not True
            or not isinstance(pr.get("head"), dict) or not isinstance(pr.get("base"), dict)
            or pr["head"].get("sha") != payload["head"] or pr["head"].get("ref") != payload["source_branch"]
            or pr["base"].get("ref") != "develop"
            or any(not isinstance(pr[side].get("repo"), dict) or pr[side]["repo"].get("full_name") != record["repo"] for side in ("head", "base"))):
        raise MinorMalformed("bridge-exact-open-pull-request-unverified")
    base, preview = pr["base"].get("sha"), pr.get("merge_commit_sha")
    if (not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{40}", base)
            or not isinstance(preview, str) or not re.fullmatch(r"[0-9a-f]{40}", preview)
            or _ancestor(ctx, base, payload["head"]) != "met"):
        raise MinorMalformed("bridge-source-not-up-to-date-or-preview-unavailable")
    commit = _bridge_api(ck, ctx, record, "/git/commits/" + preview)
    if (not isinstance(commit, dict) or commit.get("sha") != preview
            or commit.get("tree", {}).get("sha") != payload["tree"]
            or [parent.get("sha") for parent in commit.get("parents", [])] != [base, payload["head"]]):
        raise MinorMalformed("bridge-test-merge-tree-or-parents-mismatch")
    gate = _bridge_server_gate(ck, ctx, record)
    checks = _bridge_api(ck, ctx, record, "/commits/" + preview + "/check-runs?per_page=100")
    statuses = _bridge_api(ck, ctx, record, "/commits/" + preview + "/status")
    if (not isinstance(checks, dict) or type(checks.get("total_count")) is not int or checks["total_count"] > 100
            or not isinstance(checks.get("check_runs"), list) or checks["total_count"] != len(checks["check_runs"])
            or not isinstance(statuses, dict) or statuses.get("sha") != preview or not isinstance(statuses.get("statuses"), list)):
        raise ObservationUnavailable("bridge-exact-test-merge-checks-unavailable")
    for name, app in gate["required"].items():
        runs = [row for row in checks["check_runs"] if isinstance(row, dict) and row.get("name") == name]
        matching_statuses = [row for row in statuses["statuses"] if isinstance(row, dict) and row.get("context") == name]
        if (runs and (len(runs) != 1 or runs[0].get("head_sha") != preview or runs[0].get("status") != "completed"
                or runs[0].get("conclusion") not in {"success", "skipped", "neutral"}
                or (app not in (None, -1) and runs[0].get("app", {}).get("id") != app))):
            raise MinorMalformed("bridge-required-check-not-green-on-exact-result")
        if matching_statuses and (len(matching_statuses) != 1 or matching_statuses[0].get("state") != "success"):
            raise MinorMalformed("bridge-required-status-not-green")
        if not runs and (not matching_statuses or app not in (None, -1)):
            raise MinorMalformed("bridge-required-check-missing-on-exact-result")
    # Client observations are not atomic base binding. Effective strict/no-bypass
    # server enforcement remains mandatory when the one merge request executes.
    again = _bridge_api(ck, ctx, record, "/pulls/" + str(number))
    if (not isinstance(again, dict) or again.get("head", {}).get("sha") != payload["head"]
            or again.get("base", {}).get("sha") != base or again.get("merge_commit_sha") != preview):
        raise MinorMalformed("bridge-target-base-or-test-result-changed")
    result = {"number": number, "head": payload["head"], "base": base, "tree": payload["tree"],
            "preview_sha": preview, "server_gate": gate, "checks_sha256": _amendment_digest(checks),
            "statuses_sha256": _amendment_digest(statuses)}
    if _BRIDGE_CODEQL_FILES.intersection(payload.get("write_paths", [])):
        if not isinstance(entry, dict):
            raise ObservationUnavailable("bridge-codeql-publication-entry-required")
        result["hosted_codeql"] = _bridge_codeql_hosted_gate(ck, ctx, record, entry, result)
    return result


"""Insertion fragment for completion_minor.py; scratch-only, no transport execution."""


def _bridge_codeql_archive_members(raw: bytes, digest: str) -> dict[str, bytes]:
    """Read a fixed bounded native-report ZIP in memory, never extract or execute."""
    import io
    import zipfile
    if (not isinstance(raw, bytes) or len(raw) > 16 * 1024 * 1024
            or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
            or hashlib.sha256(raw).hexdigest() != digest[7:]):
        raise MinorMalformed("bridge-codeql-archive-digest-or-size")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            rows = archive.infolist()
            if not 1 <= len(rows) <= 128:
                raise MinorMalformed("bridge-codeql-archive-members")
            members, total, seen = {}, 0, set()
            for row in rows:
                name = row.filename
                parts = name.rstrip("/").split("/")
                mode = row.external_attr >> 16
                if (not name or name in seen or "\\" in name or name.startswith("/")
                        or any(not part or part in {".", ".."} or part[-1] in " ." or ":" in part
                               or any(ord(char) < 32 or ord(char) == 127 for char in part)
                               or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part) for part in parts)
                        or stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR} or row.flag_bits & 1
                        or row.file_size > 8 * 1024 * 1024 or row.file_size > max(row.compress_size, 1) * 1000):
                    raise MinorMalformed("bridge-codeql-archive-member-unsafe")
                seen.add(name)
                total += row.file_size
                if total > 32 * 1024 * 1024:
                    raise MinorMalformed("bridge-codeql-archive-expanded-size")
                if not row.is_dir():
                    with archive.open(row) as stream:
                        value = stream.read(min(row.file_size + 1, 8 * 1024 * 1024 + 1))
                    if len(value) != row.file_size:
                        raise MinorMalformed("bridge-codeql-archive-member-size")
                    members[name] = value
            return members
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as exc:
        raise MinorMalformed("bridge-codeql-archive-unreadable") from exc


def _bridge_codeql_language_evidence(ck: ModuleType, ctx: RepoContext, record: dict,
                                    members: dict[str, bytes], language: str, expected: dict) -> dict:
    """Bind one actual hosted artifact's fixed fields; local/synthetic manifests alone cannot qualify."""
    if language not in {"python", "javascript-typescript"}:
        raise MinorMalformed("bridge-codeql-language")
    def require(condition, reason):
        if not condition:
            raise MinorMalformed("bridge-codeql-" + reason)
    def document(name):
        raw = members.get(name)
        require(isinstance(raw, bytes) and len(raw) <= 1024 * 1024, "document-missing-or-large")
        try:
            value = _execution_json(raw.decode("utf-8"))
        except (UnicodeError, ValueError, TypeError) as exc:
            raise MinorMalformed("bridge-codeql-document-invalid") from exc
        require(isinstance(value, dict), "document-object")
        return value
    category = "/language:" + language
    prefix = "security/codeql-" + language
    current, manifest = document(prefix + ".current.json"), document(prefix + ".manifest.json")
    hosted = document("hosted/codeql-" + language + ".json")
    require(current.get("schema") == manifest.get("schema") == "ci-audit-invocation/1"
            and hosted.get("schema") == "ci-codeql-hosted/1", "manifest-schema")
    invocation = manifest.get("invocation_id")
    require(isinstance(invocation, str) and re.fullmatch(r"[0-9a-f]{32}", invocation) is not None, "invocation-identity")
    source = manifest.get("source")
    require(isinstance(source, dict) and source.get("worktree_dirty") is False
            and (source.get("head"), source.get("tree"), source.get("parents"))
                == (expected["preview_sha"], expected["tree"], [expected["base"], expected["head"]]), "tested-source")
    source_files = source.get("files")
    require(isinstance(source_files, list) and all(isinstance(row, dict) and set(row) == {"path", "sha256"} for row in source_files)
            and all(isinstance(row["path"], str) and re.fullmatch(r"[0-9a-f]{64}", str(row["sha256"])) is not None for row in source_files)
            and len({row["path"] for row in source_files}) == len(source_files)
            and {row["path"]: row["sha256"] for row in source_files} == expected["source_files"], "source-file-digests")
    require(manifest.get("source_sha256") == _amendment_digest(source), "source-digest")
    analysis = source.get("analysis")
    require(isinstance(analysis, dict) and set(analysis) == {"schema", "sha256", "files", "clean"}
            and analysis.get("schema") == "codeql-worktree/1" and analysis.get("clean") is True
            and type(analysis.get("files")) is int and 0 < analysis["files"] <= 20000
            and re.fullmatch(r"[0-9a-f]{64}", str(analysis.get("sha256"))) is not None
            and manifest.get("analysis_after") == analysis, "analyzed-source-drift-or-unclean")
    fields = ("invocation_id", "source", "source_sha256", "config_sha256", "language", "category", "scope")
    require(all(current.get(field) == manifest.get(field) for field in fields)
            and current.get("status") == "running" and current.get("outputs") == [] and current.get("output_valid") is False,
            "current-invocation")
    require(manifest.get("scope") == "codeql-" + language and manifest.get("language") == language
            and manifest.get("category") == category and manifest.get("config_sha256") == expected["source_files"]["scripts/ci/codeql-config.yml"]
            and manifest.get("status") == "complete" and manifest.get("output_valid") is True
            and type(manifest.get("scanner_exit_code")) is int and manifest["scanner_exit_code"] == 0,
            "terminal-manifest")
    tool = manifest.get("tool", {})
    require(isinstance(tool, dict) and isinstance(tool.get("bundle"), dict), "tool-object")
    version = tool.get("version")
    require(tool.get("name") == "CodeQL" and isinstance(version, str) and 0 < len(version) <= 128
            and "unavailable" not in version.lower() and tool.get("bundle", {}).get("version") == version
            and re.fullmatch(r"[0-9a-f]{64}", str(tool.get("bundle", {}).get("executable_sha256"))) is not None,
            "tool-bundle")
    packs = tool.get("query_packs")
    pack_name = "codeql/python-queries" if language == "python" else "codeql/javascript-queries"
    require(isinstance(packs, list) and len(packs) == 1 and isinstance(packs[0], dict)
            and packs[0].get("name") == pack_name and isinstance(packs[0].get("version"), str)
            and 0 < len(packs[0]["version"]) <= 128 and "unavailable" not in packs[0]["version"].lower()
            and all(re.fullmatch(r"[0-9a-f]{64}", str(packs[0].get(field))) is not None
                    for field in ("content_sha256", "metadata_sha256")), "query-pack")
    outputs = manifest.get("outputs")
    require(isinstance(outputs, list) and len(outputs) == 3 and all(isinstance(row, dict) for row in outputs), "output-grid")
    by_role = {row.get("role"): row for row in outputs}
    require(set(by_role) == {"primary", "version", "packs"}, "output-roles")
    stem = prefix + "." + invocation
    for role, suffix in (("primary", ".sarif"), ("version", ".version.json"), ("packs", ".packs.txt")):
        output = by_role[role]
        raw = members.get(stem + suffix)
        require(set(output) == {"role", "path", "sha256", "bytes"} and output["path"] == stem + suffix
                and isinstance(raw, bytes) and type(output["bytes"]) is int and output["bytes"] == len(raw)
                and output["sha256"] == hashlib.sha256(raw).hexdigest(), "output-binding")
    require(document(stem + ".version.json").get("version") == version, "actual-version")
    sarif = document(stem + ".sarif")
    runs = sarif.get("runs")
    require(sarif.get("version") == "2.1.0" and isinstance(runs, list) and len(runs) == 1, "sarif-schema")
    run = runs[0]
    require(isinstance(run, dict) and isinstance(run.get("tool"), dict) and isinstance(run["tool"].get("driver"), dict) and run["tool"]["driver"].get("name") == "CodeQL"
            and isinstance(run.get("automationDetails"), dict) and run["automationDetails"].get("id") == category and isinstance(run.get("results"), list), "sarif-category")
    require(isinstance(hosted.get("setup"), dict), "hosted-setup-object")
    require(hosted.get("source") == source and hosted.get("invocation") == {"invocation_id": invocation,
        "manifest_sha256": hashlib.sha256(members[prefix + ".manifest.json"]).hexdigest()}
        and hosted.get("config_sha256") == manifest["config_sha256"]
        and hosted.get("workflow_sha256") == expected["source_files"][".github/workflows/codeql.yml"]
        and hosted.get("setup", {}).get("codeql_version") == version
        and isinstance(hosted.get("setup", {}).get("codeql_path"), str) and hosted["setup"]["codeql_path"], "hosted-manifest-binding")
    def positive_id_matches(value, expected_id):
        return (type(expected_id) is int and expected_id > 0
                and ((type(value) is int and value == expected_id)
                     or (isinstance(value, str) and value == str(expected_id))))
    github = hosted.get("github")
    require(isinstance(github, dict) and all(positive_id_matches(github.get(field), expected[field]) for field in ("run_id", "run_attempt", "pr_number"))
            and github.get("head_sha") == expected["head"] and github.get("base_sha") == expected["base"]
            and github.get("job_name") == "Analyze (" + language + ")", "hosted-run-binding")
    upload = hosted.get("upload", {})
    require(isinstance(upload, dict), "upload-object")
    sarif_id = upload.get("sarif_id")
    require(isinstance(sarif_id, str) and re.fullmatch(r"[A-Za-z0-9-]{1,128}", sarif_id) is not None, "upload-id")
    processing = _bridge_api(ck, ctx, record, "/code-scanning/sarifs/" + sarif_id)
    require(isinstance(processing, dict) and processing.get("processing_status") == "complete", "upload-processing")
    analyses = _bridge_api(ck, ctx, record, "/code-scanning/analyses?sarif_id=" + sarif_id + "&per_page=100")
    require(isinstance(analyses, list) and len(analyses) == 1 and isinstance(analyses[0], dict), "analysis-observation")
    analysis = analyses[0]
    require(analysis.get("sarif_id") == sarif_id and analysis.get("commit_sha") == expected["preview_sha"]
            and analysis.get("ref") == "refs/pull/" + str(expected["pr_number"]) + "/merge"
            and analysis.get("category") == category and analysis.get("error") == ""
            and isinstance(analysis.get("tool"), dict) and analysis["tool"].get("name") == "CodeQL" and analysis["tool"].get("version") == version,
            "analysis-identity")
    require(all(name in members for name in ("summary.json", "summary.md", "metadata/environment.json"))
            and any(name.startswith("junit/") and name.endswith(".xml") for name in members), "native-report-artifacts")
    return {"language": language, "invocation_id": invocation, "sarif_id": sarif_id,
        "manifest_sha256": hashlib.sha256(members[prefix + ".manifest.json"]).hexdigest(),
        "tool_sha256": _amendment_digest(tool), "source_sha256": manifest["source_sha256"],
        "processing_sha256": _amendment_digest(processing), "analysis_sha256": _amendment_digest(analysis),
        "report_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in members.items()
            if name in {"summary.json", "summary.md", "metadata/environment.json"} or name.startswith("junit/")}}

"""Additional insertion fragment; transport remains a separately reviewed prerequisite."""


_BRIDGE_CODEQL_FILES = frozenset({".github/workflows/codeql.yml", "scripts/ci/profiles.py", "scripts/ci/verify_scenarios.py",
    "scripts/ci/run.py", "scripts/ci/reporting.py", "scripts/ci/codeql-config.yml"})


def _bridge_codeql_hosted_gate(ck: ModuleType, ctx: RepoContext, record: dict, entry: dict, target: dict) -> dict | None:
    """Additional fixed merge prerequisite; never authority, a first-PR gate or a new host action."""
    payload = entry["page"]["payload"]
    if not _BRIDGE_CODEQL_FILES.intersection(payload["write_paths"]):
        return None
    import base64
    from urllib.parse import quote
    def require(condition, reason):
        if not condition:
            raise ObservationUnavailable("bridge-codeql-" + reason)
    require(entry["page"].get("kind") == "maintenance-bootstrap-publication"
            and record.get("repo") == "bendourthe/Nexus-Hub", "publication-binding")
    actor, _identity = _bridge_publication_actor(ck, ctx, payload["head"], payload["actor"])
    source_files = {}
    for path in sorted(_BRIDGE_CODEQL_FILES):
        # Bind actual Git blob bytes, not Windows checkout newline conversions.
        oid = actor._git_out("rev-parse", payload["head"] + ":" + path)
        require(isinstance(oid, str) and re.fullmatch(r"[0-9a-f]{40}", oid) is not None, "source-blob-unavailable")
        blob = _bridge_api(ck, ctx, record, "/git/blobs/" + oid)
        require(isinstance(blob, dict) and blob.get("sha") == oid and blob.get("encoding") == "base64"
                and type(blob.get("size")) is int and 0 <= blob["size"] <= 1024 * 1024
                and isinstance(blob.get("content"), str) and len(blob["content"]) <= 2 * 1024 * 1024, "source-blob-unverified")
        try:
            raw = base64.b64decode("".join(blob["content"].split()), validate=True)
        except (ValueError, TypeError) as exc:
            raise ObservationUnavailable("bridge-codeql-source-blob-invalid") from exc
        require(len(raw) == blob["size"] and hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == oid,
                "source-blob-identity")
        source_files[path] = hashlib.sha256(raw).hexdigest()
    listing = _bridge_api(ck, ctx, record, "/actions/workflows/codeql.yml/runs?event=pull_request&branch=" + quote(payload["source_branch"], safe="") + "&per_page=100")
    require(isinstance(listing, dict) and type(listing.get("total_count")) is int and listing["total_count"] <= 100
            and isinstance(listing.get("workflow_runs"), list) and len(listing["workflow_runs"]) == listing["total_count"], "run-list-unavailable")
    candidates = []
    for run in listing["workflow_runs"]:
        if not isinstance(run, dict):
            continue
        pulls = run.get("pull_requests")
        if (isinstance(pulls, list) and any(isinstance(pr, dict) and pr.get("number") == target["number"]
                and pr.get("head", {}).get("sha") == target["head"] and pr.get("base", {}).get("sha") == target["base"] for pr in pulls)):
            require(type(run.get("id")) is int and run["id"] > 0 and type(run.get("run_number")) is int
                    and type(run.get("run_attempt")) is int and run["run_attempt"] > 0, "run-identity")
            candidates.append(run)
    require(bool(candidates), "hosted-run-missing")
    candidate = max(candidates, key=lambda row: (row["run_number"], row["id"]))
    run_id, attempt = candidate["id"], candidate["run_attempt"]
    run = _bridge_api(ck, ctx, record, "/actions/runs/" + str(run_id) + "/attempts/" + str(attempt))
    require(isinstance(run, dict) and run.get("id") == run_id and run.get("run_attempt") == attempt
            and run.get("path") == ".github/workflows/codeql.yml" and run.get("event") == "pull_request"
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and isinstance(run.get("head_repository"), dict) and run["head_repository"].get("full_name") == record["repo"]
            and run.get("head_sha") in {target["head"], target["preview_sha"]}, "run-not-successful")
    jobs = _bridge_api(ck, ctx, record, "/actions/runs/" + str(run_id) + "/attempts/" + str(attempt) + "/jobs?per_page=100")
    require(isinstance(jobs, dict) and type(jobs.get("total_count")) is int and jobs["total_count"] <= 100
            and isinstance(jobs.get("jobs"), list) and len(jobs["jobs"]) == jobs["total_count"], "jobs-unavailable")
    artifacts = _bridge_api(ck, ctx, record, "/actions/runs/" + str(run_id) + "/artifacts?per_page=100")
    require(isinstance(artifacts, dict) and type(artifacts.get("total_count")) is int and artifacts["total_count"] <= 100
            and isinstance(artifacts.get("artifacts"), list) and len(artifacts["artifacts"]) == artifacts["total_count"], "artifacts-unavailable")
    expected = {**target, "run_id": run_id, "run_attempt": attempt, "pr_number": target["number"], "source_files": source_files}
    steps = {"Set up provisioned CodeQL CLI", "Perform native CodeQL Analysis", "Select validated current SARIF",
        "Upload CodeQL SARIF", "Retain hosted CodeQL observations", "Publish native profile summary", "Upload native CodeQL reports"}
    languages = []
    for language in ("python", "javascript-typescript"):
        matching = [job for job in jobs["jobs"] if isinstance(job, dict) and job.get("name") == "Analyze (" + language + ")"]
        require(len(matching) == 1, "language-job-missing-or-duplicate")
        job = matching[0]
        require(type(job.get("id")) is int and job["id"] > 0 and job.get("run_id") == run_id
                and job.get("status") == "completed" and job.get("conclusion") == "success"
                and job.get("head_sha") == run.get("head_sha") and isinstance(job.get("steps"), list), "language-job-unverified")
        for name in steps:
            matching_steps = [step for step in job["steps"] if isinstance(step, dict) and step.get("name") == name]
            require(len(matching_steps) == 1 and matching_steps[0].get("status") == "completed"
                    and matching_steps[0].get("conclusion") == "success", "language-step-unverified")
        matching_artifacts = [row for row in artifacts["artifacts"] if isinstance(row, dict) and row.get("name") == "reports-codeql-" + language]
        require(len(matching_artifacts) == 1, "language-artifact-missing-or-duplicate")
        artifact = matching_artifacts[0]
        require(type(artifact.get("id")) is int and artifact["id"] > 0 and artifact.get("expired") is False
                and type(artifact.get("size_in_bytes")) is int and 0 < artifact["size_in_bytes"] <= 16 * 1024 * 1024
                and isinstance(artifact.get("digest"), str) and re.fullmatch(r"sha256:[0-9a-f]{64}", artifact["digest"]) is not None
                and artifact.get("workflow_run", {}).get("id") == run_id
                and artifact["workflow_run"].get("head_sha") == run.get("head_sha"), "language-artifact-unverified")
        # No transport implementation is inferred from fixture bytes or a local path.
        raw = _bridge_codeql_artifact(ck, ctx, record, entry, artifact, run_id, attempt)
        members = _bridge_codeql_archive_members(raw, artifact["digest"])
        proof = _bridge_codeql_language_evidence(ck, ctx, record, members, language, expected)
        languages.append({**proof, "job_id": job["id"], "artifact_id": artifact["id"], "artifact_digest": artifact["digest"]})
    # Refresh the exact attempt after reads; a newer attempt cannot borrow an old success.
    latest = _bridge_api(ck, ctx, record, "/actions/runs/" + str(run_id))
    require(isinstance(latest, dict) and latest.get("id") == run_id and latest.get("run_attempt") == attempt
            and latest.get("head_sha") == run["head_sha"] and latest.get("status") == "completed" and latest.get("conclusion") == "success", "run-attempt-changed")
    return {"publication_receipt_sha256": _amendment_digest(entry), "contribution_sha256": _amendment_digest(payload["contribution"]),
        "head": target["head"], "base": target["base"], "preview_sha": target["preview_sha"], "tree": target["tree"],
        "run_id": run_id, "run_attempt": attempt, "languages": languages}


def _bridge_codeql_terminal_seal(key, record, receipt_id, identity, frame, observation):
    return hmac.new(key, b"v415-codeql-read-projection\0" + approval_binding.canonical({
        "nonce": record["nonce"], "receipt_id": receipt_id, "observation_id": identity,
        "handle": frame["handle"], "process": frame["process"], "exit_code": frame.get("exit_code"),
        "observation": observation}), hashlib.sha256).hexdigest()


def _bridge_codeql_terminal_valid(key, record, receipt_id, identity, frame, prior):
    cached = prior.get("read_observation")
    return (isinstance(cached, dict) and set(cached) == {"state", "observed_at", "kind"}
        and cached.get("state") == "ended" and cached.get("kind") in {"codeql-artifact-bytes-observed", "process-ended-observed"}
        and isinstance(cached.get("observed_at"), str) and prior.get("result_verified") is True
        and prior.get("native_bridge") == {"receipt_id": receipt_id, "observation_id": identity}
        and prior.get("handle") == frame["handle"] and prior.get("process") == frame["process"]
        and prior.get("exit_code") == frame.get("exit_code")
        and hmac.compare_digest(str(prior.get("read_observation_hmac", "")),
            _bridge_codeql_terminal_seal(key, record, receipt_id, identity, frame, cached)))


def _bridge_codeql_artifact(ck, ctx, record, entry, artifact, run_id, attempt):
    """Observe fixed immutable artifact bytes, never a reserved effect or known exit by inference."""
    import run_plan
    context = {"artifact_id": artifact["id"], "artifact_digest": artifact["digest"], "artifact_size": artifact["size_in_bytes"],
        "run_id": run_id, "run_attempt": attempt, "publication_receipt_sha256": _amendment_digest(entry)}
    identity = _amendment_digest({"purpose": "codeql-artifact-observation", "context": context, "nonce": record["nonce"]})
    command = [ctx.gh, "api", "--hostname", "github.com", "--method", "GET",
        "repos/bendourthe/Nexus-Hub/actions/artifacts/" + str(artifact["id"]) + "/zip",
        "-H", "Accept: application/vnd.github+json", "-H", "X-GitHub-Api-Version: 2026-03-10"]
    result = run_plan.dispatch_authority_operation(ctx, record.record_path, identity, command,
        run_nonce=record["nonce"], artifact_read=context)
    if (result.get("purpose") != "codeql-artifact-observation" or result.get("observation_id") != identity
            or "operation_id" in result or result.get("read_context") != context or result.get("run_nonce") != record["nonce"]
            or result.get("command_sha256") != hashlib.sha256(approval_binding.canonical(command)).hexdigest()
            or result.get("exit_code") not in (None, 0)):
        raise ObservationUnavailable("bridge-codeql-artifact-observation-binding")
    lifecycle = run_plan.observe_authority_process(result)
    if result.get("exit_code") is None and lifecycle["state"] != "ended":
        from types import SimpleNamespace
        scope = SimpleNamespace(minor=True, label=record.get("minor"), repo_root=ctx.root)
        try:
            previous = run_plan.read_continuation(scope, record.record_path, record)
            disposition = (previous or {}).get("disposition")
            if not isinstance(disposition, dict):
                raise ValueError("terminal observation disposition must be an object")
            jobs = disposition.get("completed_jobs")
            if not isinstance(jobs, list) or any(not isinstance(job, dict) for job in jobs):
                raise ValueError("terminal observations must be a list of job objects")
            prior = next((job for job in jobs if job.get("id") == "bridge:codeql-read:" + identity), {})
            key = ck._secret(create=False)
            retained_terminal = key is not None and _bridge_codeql_terminal_valid(
                key, record, _amendment_digest(entry), identity, result, prior)
        except (OSError, ValueError, TypeError, KeyError, run_plan.RunnerError):
            retained_terminal = False
        if not retained_terminal:
            raise ObservationUnavailable("bridge-codeql-artifact-response-pending: " + result["handle"])
    path = Path(result.get("stdout_path", ""))
    directory = run_plan.codeql_observation_directory(record.record_path, record["nonce"])
    captured = result.get("stdout_identity", {})
    if (path.parent != directory or not path.name.startswith(identity + ".") or not path.name.endswith(".stdout")
            or type(captured.get("device")) is not int or type(captured.get("inode")) is not int):
        raise ObservationUnavailable("bridge-codeql-artifact-path-unverified")
    raw = _bridge_read_bytes(path, expected_identity=(captured["device"], captured["inode"]), max_bytes=16 * 1024 * 1024)
    if len(raw) != artifact["size_in_bytes"] or hashlib.sha256(raw).hexdigest() != artifact["digest"][7:]:
        raise ObservationUnavailable("bridge-codeql-artifact-bytes-unverified")
    # Completeness/CRC/member validation is independent evidence of bytes only.
    _bridge_codeql_archive_members(raw, artifact["digest"])
    return raw


"""Native read-observation projection insertion fragment; scratch only."""


def authority_bridge_read_state(ck: ModuleType, ctx: RepoContext, record: dict, previous_jobs: list[dict] | None = None) -> dict:
    """Project authenticated fixed read processes; bytes never grant a remote effect."""
    import run_plan
    result = {"jobs": [], "external_conditions": [], "condition_resolutions": [], "work": []}
    directory = run_plan.codeql_observation_directory(record.record_path, record["nonce"])
    if not directory.exists():
        return result
    if directory.resolve() != directory.absolute() or any(path.is_symlink() for path in (directory, *directory.parents)):
        raise ObservationUnavailable("bridge-codeql-observation-directory-unverified")
    paths = list(directory.glob("*.json"))
    if len(paths) > 128:
        raise ObservationUnavailable("bridge-codeql-observation-count-exceeded")
    entries = {_amendment_digest(entry): entry for entry in authority_bridge_history(ck, ctx, record)
               if entry["page"]["kind"] == "maintenance-bootstrap-publication"}
    key = ck._secret(create=False)
    if key is None:
        raise ObservationUnavailable("bridge-codeql-observation-key-unavailable")
    prior_by_id = {item["id"]: item for item in (previous_jobs or []) if isinstance(item, dict) and isinstance(item.get("id"), str)}
    groups = {}
    for path in sorted(paths):
        frame = _execution_json(_bridge_read_bytes(path).decode("utf-8"))
        if not isinstance(frame, dict):
            raise ObservationUnavailable("bridge-codeql-observation-object-required")
        seal = hmac.new(key, b"v415-codeql-artifact-observation\0" + approval_binding.canonical(
            {name: child for name, child in frame.items() if name != "observation_hmac"}), hashlib.sha256).hexdigest()
        context = frame.get("read_context")
        if (not isinstance(context, dict) or frame.get("purpose") != "codeql-artifact-observation"
                or "operation_id" in frame or frame.get("run_nonce") != record["nonce"]
                or not hmac.compare_digest(str(frame.get("observation_hmac", "")), seal)
                or set(context) != {"artifact_id", "artifact_digest", "artifact_size", "run_id", "run_attempt", "publication_receipt_sha256"}
                or any(type(context.get(field)) is not int or context[field] <= 0 for field in ("artifact_id", "artifact_size", "run_id", "run_attempt"))
                or context["artifact_size"] > 16 * 1024 * 1024
                or re.fullmatch(r"sha256:[0-9a-f]{64}", str(context.get("artifact_digest"))) is None):
            raise ObservationUnavailable("bridge-codeql-observation-authentication-failed")
        receipt_id = context["publication_receipt_sha256"]
        entry = entries.get(receipt_id)
        if entry is None or not _BRIDGE_CODEQL_FILES.intersection(entry["page"]["payload"]["write_paths"]):
            raise ObservationUnavailable("bridge-codeql-observation-publication-context-changed")
        identity = _amendment_digest({"purpose": "codeql-artifact-observation", "context": context, "nonce": record["nonce"]})
        command = [ctx.gh, "api", "--hostname", "github.com", "--method", "GET",
            "repos/bendourthe/Nexus-Hub/actions/artifacts/" + str(context["artifact_id"]) + "/zip",
            "-H", "Accept: application/vnd.github+json", "-H", "X-GitHub-Api-Version: 2026-03-10"]
        if (path.name != identity + ".json" or frame.get("observation_id") != identity
                or frame.get("command_sha256") != hashlib.sha256(approval_binding.canonical(command)).hexdigest()):
            raise ObservationUnavailable("bridge-codeql-observation-command-changed")
        lifecycle = run_plan.observe_authority_process(frame)
        prior = prior_by_id.get("bridge:codeql-read:" + identity, {})
        cached = prior.get("read_observation")
        retained_terminal = _bridge_codeql_terminal_valid(key, record, receipt_id, identity, frame, prior)
        if prior.get("status") in {"succeeded", "failed"} and not retained_terminal:
            raise ObservationUnavailable("bridge-codeql-terminal-observation-unverified")
        terminal = lifecycle["state"] == "ended" or type(frame.get("exit_code")) is int or retained_terminal
        verified, diagnostic = False, "Complete immutable artifact bytes are not verified"
        if terminal:
            try:
                # The cache exists and is authenticated above. No dispatcher is called here.
                captured = frame.get("stdout_identity", {})
                stdout = Path(frame.get("stdout_path", ""))
                if (stdout.parent != directory or not stdout.name.startswith(identity + ".") or not stdout.name.endswith(".stdout")
                        or type(captured.get("device")) is not int or type(captured.get("inode")) is not int
                        or frame.get("exit_code") not in (None, 0)):
                    raise MinorMalformed("artifact-result-binding")
                raw = _bridge_read_bytes(stdout, expected_identity=(captured["device"], captured["inode"]), max_bytes=16 * 1024 * 1024)
                if len(raw) != context["artifact_size"] or hashlib.sha256(raw).hexdigest() != context["artifact_digest"][7:]:
                    raise MinorMalformed("artifact-result-bytes")
                _bridge_codeql_archive_members(raw, context["artifact_digest"])
                verified = True
                diagnostic = "Exact captured immutable artifact bytes independently verified; command exit is not inferred"
            except (OSError, ValueError, TypeError, KeyError, MinorMalformed) as exc:
                diagnostic = "Original process ended; artifact-byte verification remains unavailable (" + type(exc).__name__ + ")"
        if terminal:
            cached = copy.deepcopy(cached) if retained_terminal else {"state": "ended", "observed_at": ck._now(),
                "kind": "codeql-artifact-bytes-observed" if verified else "process-ended-observed"}
            diagnostic = "Original process end is independently retained; artifact byte eligibility is rechecked separately; command exit is never inferred"
        status = "succeeded" if terminal else "running" if lifecycle["state"] == "running" else "observation-timeout"
        condition_id = "bridge:codeql-artifact:" + identity
        binding = {"receipt_id": receipt_id, "observation_id": identity}
        result["jobs"].append({"id": "bridge:codeql-read:" + identity, "name": "Hosted artifact process observation",
            "status": status, "handle": frame["handle"], "process": frame["process"], "observed_at": cached["observed_at"] if terminal else ck._now(), "observation_attempted_at": ck._now(),
            "job_created_at": frame["job_created_at"], "exit_code": frame.get("exit_code"),
            "result_verified": terminal, "result_kind": cached["kind"] if terminal else "codeql-artifact-observation-pending",
            "read_observation": cached if terminal else None, "read_observation_hmac": _bridge_codeql_terminal_seal(key, record, receipt_id, identity, frame, cached) if terminal else None,
            "evidence": diagnostic + "; artifact " + str(context["artifact_id"]) + "; expected " + context["artifact_digest"],
            "resume_when": "Observe this same process and reconcile its bound artifact bytes through the existing guarded publication consumer; no merge allowance or retry follows from this observation.",
            "native_bridge": binding})
        if terminal:
            result["external_conditions"].append({"id": condition_id, "title": "Hosted artifact bytes remain unverified",
                "observed_at": frame["observed_at"], "evidence": "Artifact " + str(context["artifact_id"]) + "; expected " + context["artifact_digest"] + "; process exit remains separately observed.",
                "resume_when": "Reconcile the same authenticated read observation or a genuinely observed newer hosted artifact through the existing consumer; never redispatch a merge or silently redownload the uncertain artifact.", "native_bridge": binding})
            if verified:
                result["condition_resolutions"].append({"condition_id": condition_id, "verified": True,
                    "evidence": "Opened file identity, bounded size, exact API archive digest and complete ZIP independently verify these bytes only; no effect or command exit is inferred."})
        groups.setdefault(receipt_id, []).append((status, verified, identity))
    operations = authority_bridge_operation_history(ck, ctx, record)
    for receipt_id, rows in groups.items():
        if not all(status == "succeeded" and verified for status, verified, _identity in rows):
            continue
        entry = entries[receipt_id]
        if _bridge_operation_id(entry, "green-merge") in operations:
            continue  # Already reserved effects use their existing reconciliation/jobs, never another allowance.
        try:
            _bridge_publication_actor(ck, ctx, entry["page"]["payload"]["head"], entry["page"]["payload"]["actor"])
            current = approval_binding.current_host_context(ck._runs_dir(), record, ck._host_cwds(ctx), historical_cwds=ck.historical_host_cwds(record), deadline=ctx.budget.deadline)
            authorized = approval_binding.full_access_authorization(record, current)
        except (OSError, ValueError, TypeError):
            authorized = False
        context_condition = "bridge:codeql-context:" + receipt_id
        result["external_conditions"].append({"id": context_condition, "title": "Captured publication context requires verification",
            "observed_at": ck._now(), "evidence": "The exact captured source actor and current full-access owner must both be verified; artifact bytes establish neither authority nor a remote effect.",
            "resume_when": "The existing native owner and exact registered actor checks verify the same captured publication context; use the supported resume/reconciliation path without another effect dispatch."})
        if authorized:
            result["condition_resolutions"].append({"condition_id": context_condition, "verified": True,
                "evidence": "Current native full-access owner and exact captured source actor were independently rechecked; the original guarded consumer still enforces all hosted predicates and finite allowances."})
            try:
                run_plan.require_authority_process_capability()
            except run_plan.RunnerError:
                continue  # Cached bytes remain readable; a new hosting dispatch is not feasible.
            result["work"].append({"id": "bridge:codeql-reconcile:" + receipt_id,
                "title": "Reconcile the captured publication with verified hosted artifact bytes", "authorized": True, "feasible": True,
                "evidence": "Current captured publication and source context retain authority for the existing guarded consumer; verified artifact observations " + ", ".join(identity for _status, _verified, identity in rows) + ". Full hosted checks and the original finite merge gate still apply.",
                "authorization": {"class": "supplement-v415-authority", "request": {"receipt_id": receipt_id, "operation": "green-merge"}}})
    return result


_BRIDGE_ATTRIBUTION_FAILURES = {
    "No attribution guard active.": "guard-inactive",
    "Repository overrides the guard.": "repository-overrides-guard",
    "Attribution guard missing or modified.": "guard-missing-or-modified",
    "Attribution guard version differs.": "guard-version-differs",
    "Installed Python is unavailable.": "guard-interpreter-unavailable",
    "Attribution hook missing or modified:": "hook-missing-or-modified",
}


def _bridge_preflight_path(record: dict, entry: dict, ctx: object = None) -> Path:
    # A plain record dict (a projection input) carries no path; derive it from the repository context.
    record_path = getattr(record, "record_path", None) or ctx.scoped_record_path("minor:" + record["minor"])
    return record_path.parent / "publication-jobs" / (_amendment_digest(entry) + ".attribution.json")


def _bridge_attribution_failure(ck: ModuleType, record: dict, entry: dict, actor: dict, cli: Path, code: int, output: str) -> str:
    # Keep diagnostic facts, never arbitrary command output, credentials or repair authority.
    condition = next((value for text, value in _BRIDGE_ATTRIBUTION_FAILURES.items() if text in output[:32768]), "preflight-unverified")
    event = {"receipt_id": _amendment_digest(entry), "actor": actor, "cli_sha256": hashlib.sha256(cli.read_bytes()).hexdigest(),
             "exit_code": code, "condition": condition, "output_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest(),
             "next_action": "Review the attribution guard condition within authorized repair scope, then retry the same push consumer."}
    key = ck._secret(create=False)
    if key is None:
        raise MinorMalformed("bridge-preflight-diagnostic-key-unavailable")
    event["hmac"] = hmac.new(key, b"v415-bridge-preflight\0" + approval_binding.canonical(event), hashlib.sha256).hexdigest()
    path = _bridge_preflight_path(record, entry)
    if path.parent.resolve() != path.parent.absolute() or any(parent.is_symlink() for parent in path.parents):
        raise MinorMalformed("bridge-preflight-directory-not-canonical")
    path.parent.mkdir(parents=True, exist_ok=True)
    ck._restrict(path.parent, directory=True)
    approval_binding._write_private(path, event)
    return condition


def _bridge_effect_target(ck: ModuleType, ctx: RepoContext, record: dict, entry: dict, operation: str) -> tuple[dict, list[str]]:
    page, payload = entry["page"], entry["page"]["payload"]
    repo = record["repo"]
    if operation in {"prepare-release-notes", "release-notes"}:
        current = approval_binding.current_host_context(ck._runs_dir(), record, ck._host_cwds(ctx), historical_cwds=ck.historical_host_cwds(record), deadline=ctx.budget.deadline)
        approval_binding.authorization(ck.project(record, BRIDGE_NOTES_VERSION), "release", {"release_version": BRIDGE_NOTES_VERSION, "tag": BRIDGE_NOTES_VERSION}, current)
        if operation == "prepare-release-notes":
            path = record.record_path.parent / "release-notes" / (record.record_path.stem + "-" + _amendment_digest(entry) + "-" + BRIDGE_NOTES_VERSION + ".md")
            return {"path": str(path), "notes_sha256": payload["notes_sha256"], "version": BRIDGE_NOTES_VERSION}, ["native:prepare-release6-notes", str(path), payload["notes_sha256"]]
        release = ck._gh_json(ctx, repo, "release", "view", BRIDGE_NOTES_VERSION, "--json", "tagName,isDraft,body")
        if not isinstance(release, dict) or release.get("tagName") != BRIDGE_NOTES_VERSION or release.get("isDraft") is not False:
            raise MinorMalformed("bridge-published-release6-required-before-notes-effect")
        return {"tag": BRIDGE_NOTES_VERSION, "notes_sha256": payload["notes_sha256"]}, ["native:verify-release6-notes", BRIDGE_NOTES_VERSION, payload["notes_sha256"]]
    if operation == "repo-description":
        observed = ck._gh_json(ctx, repo, "repo", "view", "--json", "description")
        if not isinstance(observed, dict) or (observed.get("description") or "") not in {payload["expected"], payload["value"]}:
            raise MinorMalformed("bridge-description-current-value-changed")
        return {"field": "description", "expected": payload["expected"], "value_sha256": payload["value_sha256"]}, [ctx.gh, "api", "--method", "PATCH", "repos/" + repo, "--raw-field", "description=" + payload["value"]]
    actor, _identity = _bridge_publication_actor(ck, ctx, payload["head"], payload["actor"])
    if operation == "push":
        cli = Path(__file__).resolve().with_name("nexus_hub_cli.py")
        if not cli.is_file() or not Path(sys.executable).is_absolute():
            raise MinorMalformed("bridge-qualified-attribution-cli-unavailable")
        # Standalone required preflight, before reserving any remote allowance.
        rc, stdout, stderr = ck._run_with_stderr([sys.executable, "-B", str(cli), "attribution", "check"], actor.budget, cwd=actor.root)
        output = stdout + "\n" + stderr
        if rc:
            condition = _bridge_attribution_failure(ck, record, entry, _identity, cli, rc, output)
            raise MinorMalformed("bridge-attribution-check-failed-before-reservation: " + condition + "; " + str(_bridge_preflight_path(record, entry)))
        return {"repo": repo, "push_remote_url": page["push_remote_url"], "branch": payload["source_branch"], "head": payload["head"],
                "attribution": {"cli_sha256": hashlib.sha256(cli.read_bytes()).hexdigest(), "exit_code": 0,
                                "output_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest()}}, [actor.git, "-C", str(actor.root), "push", "origin", payload["head"] + ":refs/heads/" + payload["source_branch"]]
    states = authority_bridge_operation_history(ck, ctx, record)
    previous = "push" if operation == "pr-create" else "pr-create"
    dependency = states.get(_bridge_operation_id(entry, previous))
    if dependency is None or dependency["state"] != "completed":
        raise MinorMalformed("bridge-publication-dependency-not-observed")
    if operation == "pr-create":
        if _bridge_observe_effect(ck, ctx, record, entry, "push", dependency["target"]) is None:
            raise MinorMalformed("bridge-pinned-remote-source-head-no-longer-observed")
        _bridge_prs(ck, ctx, record, payload)
        return {"repo": repo, "branch": payload["source_branch"], "head": payload["head"], "base_branch": "develop"}, [ctx.gh, "pr", "create", "--head", payload["source_branch"], "--base", "develop", "--title=" + payload["pr_title"], "--body=" + payload["pr_body"], "--repo", repo]
    number = dependency["evidence"]["proof"]["number"]
    target = _bridge_checked_merge(ck, ctx, record, payload, number, entry=entry)
    # The supported async API's explicit no-bypass option is stronger than a
    # client-only precheck. Acceptance remains pending, never merge success.
    command = [ctx.gh, "api", "--method", "PUT", "repos/" + repo + "/pulls/" + str(number) + "/merge-async",
               "-H", "Accept: application/vnd.github+json", "-H", "X-GitHub-Api-Version: 2026-03-10",
               "--raw-field", "sha=" + payload["head"], "--raw-field", "merge_method=merge",
               "--raw-field", "merge_action=direct_merge", "--field", "bypass_rules=false"]
    return target, command


def _bridge_observe_effect(ck: ModuleType, ctx: RepoContext, record: dict, entry: dict, operation: str, target: dict) -> dict | None:
    payload, repo = entry["page"]["payload"], record["repo"]
    if operation == "prepare-release-notes":
        path = Path(target["path"])
        expected = record.record_path.parent / "release-notes" / (record.record_path.stem + "-" + _amendment_digest(entry) + "-" + BRIDGE_NOTES_VERSION + ".md")
        if path != expected or target["notes_sha256"] != payload["notes_sha256"]:
            raise MinorMalformed("bridge-prepared-notes-path-or-body-changed")
        if path.exists():
            raw = _bridge_read_bytes(path)
            if raw != payload["notes"].encode("utf-8"):
                raise MinorMalformed("bridge-existing-prepared-notes-mismatch")
            return {"path": str(path), "notes_sha256": hashlib.sha256(raw).hexdigest(), "effect": "prepared", "release_published": False}
        return None
    if operation == "release-notes":
        value = ck._gh_json(ctx, repo, "release", "view", BRIDGE_NOTES_VERSION, "--json", "tagName,isDraft,body")
        if (isinstance(value, dict) and value.get("tagName") == BRIDGE_NOTES_VERSION and value.get("isDraft") is False
                and value.get("body") == payload["notes"]):
            return {"tag": BRIDGE_NOTES_VERSION, "notes_sha256": payload["notes_sha256"]}
    elif operation == "repo-description":
        value = ck._gh_json(ctx, repo, "repo", "view", "--json", "description")
        if isinstance(value, dict) and value.get("description") == payload["value"]:
            return {"field": "description", "value_sha256": payload["value_sha256"]}
    elif operation == "push":
        rc, raw = ctx.run([ctx.git, "-C", str(ctx.root), "ls-remote", "--refs", target["push_remote_url"], "refs/heads/" + target["branch"]])
        if rc == 0 and raw.strip() == target["head"] + "\trefs/heads/" + target["branch"]:
            return {"branch": target["branch"], "head": target["head"]}
    elif operation == "pr-create":
        rows = _bridge_prs(ck, ctx, record, payload)
        if rows:
            return {key: rows[0][key] for key in ("number", "url", "headRefName", "headRefOid", "baseRefName")}
    else:
        pr = _bridge_api(ck, ctx, record, "/pulls/" + str(target["number"]))
        if (not isinstance(pr, dict) or pr.get("merged") is not True or pr.get("number") != target["number"]
                or pr.get("head", {}).get("sha") != target["head"] or pr.get("base", {}).get("ref") != "develop"):
            return None
        merged = pr.get("merge_commit_sha")
        if not isinstance(merged, str) or re.fullmatch(r"[0-9a-f]{40}", merged) is None:
            return None
        commit = _bridge_api(ck, ctx, record, "/git/commits/" + merged)
        containment = _bridge_api(ck, ctx, record, "/compare/" + merged + "...develop")
        if (isinstance(commit, dict) and commit.get("sha") == merged and commit.get("tree", {}).get("sha") == target["tree"]
                and [parent.get("sha") for parent in commit.get("parents", [])] == [target["base"], target["head"]]
                and isinstance(containment, dict) and containment.get("base_commit", {}).get("sha") == merged
                and containment.get("merge_base_commit", {}).get("sha") == merged
                and containment.get("status") in {"identical", "ahead"}):
            return {"number": target["number"], "merge_sha": merged, "tree": target["tree"], "parents": [target["base"], target["head"]],
                    "preview_sha": target["preview_sha"], "target_contains_merge": True}
    return None


def _bridge_prepare_notes(ck: ModuleType, ctx: RepoContext, record: dict, entry: dict, target: dict, prior: dict) -> None:
    """Atomically publish a complete private artifact without clobbering any existing file."""
    import tempfile
    path = Path(target["path"])
    payload = entry["page"]["payload"]
    if path.parent.resolve() != path.parent.absolute() or any(parent.is_symlink() for parent in path.parents):
        raise MinorMalformed("bridge-notes-directory-is-not-canonical")
    path.parent.mkdir(parents=True, exist_ok=True)
    ck._restrict(path.parent, directory=True)
    stage = prior.get("evidence", {}).get("owned_staging")
    if stage is not None:
        if (not isinstance(stage, dict) or set(stage) != {"path", "device", "inode", "size", "sha256"}
                or not isinstance(stage["path"], str) or Path(stage["path"]).parent != path.parent
                or not Path(stage["path"]).name.startswith(".release6-notes-")
                or stage["sha256"] != payload["notes_sha256"]
                or any(type(stage[key]) is not int for key in ("device", "inode", "size"))):
            raise MinorMalformed("bridge-owned-notes-stage-invalid")
        staging = Path(stage["path"])
        if path.exists() and staging.exists():
            left, right = path.lstat(), staging.lstat()
            if ((left.st_dev, left.st_ino) == (right.st_dev, right.st_ino) == (stage["device"], stage["inode"])
                    and left.st_nlink == right.st_nlink == 2 and left.st_size == right.st_size == stage["size"]
                    and not path.is_symlink() and not staging.is_symlink()
                    and not (getattr(left, "st_file_attributes", 0) | getattr(right, "st_file_attributes", 0)) & 1024):
                with path.open("rb") as handle:
                    opened = os.fstat(handle.fileno())
                    raw = handle.read(32769)
                    final = os.fstat(handle.fileno())
                if ((opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
                        != (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns)
                        or (opened.st_dev, opened.st_ino) != (stage["device"], stage["inode"])
                        or raw != payload["notes"].encode("utf-8") or hashlib.sha256(raw).hexdigest() != stage["sha256"]):
                    raise MinorMalformed("bridge-owned-notes-stage-changed")
                current = staging.lstat()
                if (current.st_dev, current.st_ino, current.st_nlink) != (stage["device"], stage["inode"], 2):
                    raise MinorMalformed("bridge-owned-notes-stage-identity-changed")
                staging.unlink()  # Only the exact retained native staging link.
    if path.exists() or path.is_symlink():
        if _bridge_read_bytes(path) != payload["notes"].encode("utf-8"):
            raise MinorMalformed("bridge-existing-prepared-notes-mismatch")
        return
    descriptor, temporary = tempfile.mkstemp(prefix=".release6-notes-", dir=path.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload["notes"].encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        ck._restrict(temporary_path, directory=False)
        info = temporary_path.lstat()
        _bridge_save_operation(ck, record, entry, "prepare-release-notes", "ambiguous", target, prior["command"],
            {"effect_observed": False, "reason": "notes-staging-owned", "owned_staging": {
                "path": str(temporary_path), "device": info.st_dev, "inode": info.st_ino,
                "size": info.st_size, "sha256": payload["notes_sha256"]}})
        try:
            os.link(temporary_path, path)  # Atomic no-clobber; an existing file is never replaced.
        except FileExistsError:
            pass
    finally:
        temporary_path.unlink(missing_ok=True)


def _bridge_process_result(record: dict, prior: dict, process_result: dict | None) -> dict | None:
    """Read only the existing exact operation result, including after lost acknowledgment."""
    if process_result is None and getattr(record, "record_path", None) is not None:
        result_path = record.record_path.parent / "publication-jobs" / (prior["operation_id"] + ".json")
        if result_path.exists():
            process_result = _execution_json(_bridge_read_bytes(result_path).decode("utf-8"))
    if process_result is not None and (not isinstance(process_result, dict)
            or process_result.get("operation_id") != prior["operation_id"] or process_result.get("run_nonce") != record["nonce"]
            or process_result.get("command_sha256") != prior["command_sha256"]):
        raise MinorMalformed("bridge-host-result-binding-mismatch")
    return process_result


def _bridge_async_result(ck: ModuleType, ctx: RepoContext, record: dict, prior: dict, process_result: dict | None) -> dict:
    """Retain only actual bounded hosting output and poll its returned correlation once."""
    response = prior["evidence"].get("host_response")
    directory = record.record_path.parent / "publication-jobs"
    process_result = _bridge_process_result(record, prior, process_result)
    process_ended = False
    if isinstance(process_result, dict):
        import run_plan
        process_ended = run_plan.observe_authority_process(process_result)["state"] == "ended"
    if response is None and isinstance(process_result, dict) and process_ended:
        path = Path(process_result.get("stdout_path", ""))
        if path.parent != directory or not path.name.startswith(prior["operation_id"] + ".") or path.suffix != ".stdout":
            raise MinorMalformed("bridge-host-response-path-invalid")
        expected = process_result.get("stdout_identity")
        before = path.lstat()
        if (not isinstance(expected, dict) or set(expected) != {"device", "inode"}
                or any(type(expected[key]) is not int for key in expected)
                or (before.st_dev, before.st_ino) != (expected["device"], expected["inode"])):
            raise MinorMalformed("bridge-host-response-identity-changed-or-unavailable")
        raw = _bridge_read_bytes(path, expected_identity=(expected["device"], expected["inode"]))
        after = path.lstat()
        if (after.st_dev, after.st_ino) != (expected["device"], expected["inode"]):
            raise MinorMalformed("bridge-host-response-identity-changed")
        digest = hashlib.sha256(raw).hexdigest()
        if process_result.get("exit_code") is not None and digest != process_result.get("stdout_sha256"):
            raise MinorMalformed("bridge-host-response-changed")
        try:
            body = _execution_json(raw.decode("utf-8"))
        except (UnicodeDecodeError, MinorMalformed):
            body = None
        # A parent can exit while an inherited writer still owns stdout. A partial
        # or unrecognized document is never cached as a complete hosting response.
        if (isinstance(body, dict) and body.get("status") in {"pending", "merged", "enqueued", "failed"}
                and isinstance(body.get("details"), dict)):
            details = body["details"]
            complete = (body["status"] != "pending" or (
                isinstance(details.get("uuid"), str)
                and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", details["uuid"])
                and details.get("expected_head_sha") == prior["target"]["head"]
                and details.get("merge_method") == "merge" and details.get("merge_action") == "direct_merge"
                and details.get("bypass_rules") is False))
            if complete:
                response = {"path": str(path), "sha256": digest, "body": body}
    result = {"process_result": process_result}
    if response is not None:
        result["host_response"] = response
        body = response.get("body")
        details = body.get("details") if isinstance(body, dict) else None
        identity = details.get("uuid") if isinstance(details, dict) else None
        if isinstance(identity, str) and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", identity):
            if (details.get("expected_head_sha") != prior["target"]["head"] or details.get("merge_method") != "merge"
                    or details.get("merge_action") != "direct_merge" or details.get("bypass_rules") is not False):
                raise MinorMalformed("bridge-returned-merge-options-mismatch")
            result["host_correlation"] = identity
            # No invented job URL, second PUT, or assumption that acceptance is merge.
            polled = _bridge_api(ck, ctx, record, "/pulls/" + str(prior["target"]["number"]) + "/merge-async/" + identity)
            result["host_observation"] = polled
    return result


@minor_writer
def cmd_execute_v415_authority(ck: ModuleType, args: argparse.Namespace) -> int:
    """One finite dispatch under the existing lease; every later call only reconciles."""
    ctx = repo_context(ck, args)
    record = _record_for_add_class(ck, ctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    current = approval_binding.current_host_context(ck._runs_dir(), record, ck._host_cwds(ctx), historical_cwds=ck.historical_host_cwds(record), deadline=ctx.budget.deadline)
    request = {"receipt_id": args.receipt, "operation": args.operation}
    authority = authority_bridge_authorization(ck, ctx, record, request, current)
    if authority["execution_authorized"] is False:
        return ck._blocked("t027-budget-inactive-no-Claude-and-no-billing-limiter")
    entry = next(row for row in authority_bridge_history(ck, ctx, record) if _amendment_digest(row) == args.receipt)
    identity = _bridge_operation_id(entry, args.operation)
    prior = authority_bridge_operation_history(ck, ctx, record).get(identity)
    if prior is not None and prior["state"] == "completed":
        if args.operation in {"prepare-release-notes", "release-notes"}:
            proof = _bridge_observe_effect(ck, ctx, record, entry, args.operation, prior["target"])
            if proof is None:
                return ck._blocked("bridge-prepared-notes-no-longer-verified")
            print(("NOTES PREPARED " if args.operation == "prepare-release-notes" else "NOTES VERIFIED ") + json.dumps(proof, sort_keys=True))
            return 0
        print("OBSERVED completed " + identity)
        return 0
    if prior is None:
        if args.operation in AUTHORITY_BRIDGE_HOST_OPERATIONS:
            import run_plan
            try:
                run_plan.require_authority_process_capability()
            except run_plan.RunnerError as exc:
                return ck._blocked(str(exc))
        target, command = _bridge_effect_target(ck, ctx, record, entry, args.operation)
        prior = _bridge_save_operation(ck, record, entry, args.operation, "ambiguous", target, command,
                                       {"effect_observed": False, "reason": "reserved-before-dispatch"})
        # This process alone holds the winning native reservation. A crash from
        # this point spends its allowance even when no remote effect occurred.
        proof = _bridge_observe_effect(ck, ctx, record, entry, args.operation, target)
        if proof is None:
            if args.operation == "repo-description":
                observed = ck._gh_json(ctx, record["repo"], "repo", "view", "--json", "description")
                if not isinstance(observed, dict) or (observed.get("description") or "") != entry["page"]["payload"]["expected"]:
                    return ck._blocked("bridge-description-precondition-changed-before-dispatch")
            if args.operation == "green-merge":
                checked = _bridge_checked_merge(ck, ctx, record, entry["page"]["payload"], target["number"], entry=entry)
                if checked != target:
                    return ck._blocked("bridge-merge-preconditions-changed-before-dispatch")
            if args.operation == "prepare-release-notes":
                _bridge_prepare_notes(ck, ctx, record, entry, target, prior)
                process_result = None
            elif args.operation == "release-notes":
                process_result = None  # Published notes are observed, never overwritten.
            else:
                if args.operation == "pr-create":
                    dependency = authority_bridge_operation_history(ck, ctx, record).get(_bridge_operation_id(entry, "push"))
                    if dependency is None or _bridge_observe_effect(ck, ctx, record, entry, "push", dependency["target"]) is None:
                        return ck._blocked("bridge-remote-source-changed-before-pr-dispatch")
                import run_plan
                process_result = run_plan.dispatch_authority_operation(ctx, record.record_path, identity, command, run_nonce=record["nonce"])
        else:
            process_result = None
    else:
        # Never dispatch a previously reserved operation, including a failed or
        # uncertain one, regardless of restart, fresh request data or new owner.
        target, command = prior["target"], prior["command"]
        process_result = prior["evidence"].get("process_result")
        if args.operation == "prepare-release-notes":
            _bridge_prepare_notes(ck, ctx, record, entry, target, prior)
    extra = (_bridge_async_result(ck, ctx, record, prior, process_result) if args.operation == "green-merge"
             else {"process_result": _bridge_process_result(record, prior, process_result)} if args.operation in AUTHORITY_BRIDGE_HOST_OPERATIONS
             else {"process_result": process_result})
    proof = _bridge_observe_effect(ck, ctx, record, entry, args.operation, target)
    if proof is not None:
        _bridge_save_operation(ck, record, entry, args.operation, "completed", target, command,
                               {"effect_observed": True, "reason": "matching-remote-effect", "proof": proof, **extra})
        print("NOTES PREPARED " + json.dumps(proof, sort_keys=True) if args.operation == "prepare-release-notes" else "OBSERVED completed " + identity)
        return 0
    evidence = {"effect_observed": False, "reason": "host-outcome-unconfirmed", **extra}
    # Repeated provider polling belongs in the existing continuation sidecar;
    # it cannot consume the finite signed operation ledger with clock/progress rows.
    retained_response = args.operation == "green-merge" and "host_response" in prior["evidence"]
    if prior["evidence"] != evidence and not retained_response:
        _bridge_save_operation(ck, record, entry, args.operation, "ambiguous", target, command, evidence)
    return ck._blocked("bridge-operation-ambiguous-no-redispatch-allowed")


def authority_bridge_authorization(ck: ModuleType, ctx: RepoContext, record: dict, request: dict,
                                   current: dict, member: str | None = None) -> dict:
    """Read-only exact authority. Currency and finite dispatch allowances are not consumed."""
    if (not isinstance(request, dict) or set(request) != {"receipt_id", "operation"}
            or not isinstance(request["receipt_id"], str) or not re.fullmatch(r"[0-9a-f]{64}", request["receipt_id"])
            or not isinstance(request["operation"], str) or not approval_binding.full_access_authorization(record, current)):
        raise ValueError("bridge-exact-request-and-current-owner-required")
    entry = next((item for item in authority_bridge_history(ck, ctx, record) if _amendment_digest(item) == request["receipt_id"]), None)
    if entry is None or member not in (None, entry["page"]["member"]):
        raise ValueError("bridge-exact-consumed-receipt-required")
    page, operation = entry["page"], request["operation"]
    allowed = AUTHORITY_BRIDGE_OPERATIONS[page["kind"]]
    if operation not in allowed:
        raise ValueError("bridge-operation-outside-captured-kind")
    selected = _bridge_member(ck, record, page["kind"])
    publication = page["kind"] == "maintenance-bootstrap-publication"
    if not _bridge_route(ck, ctx, record, selected, publication=publication):
        raise ValueError("bridge-exact-route-unverified")
    states = authority_bridge_operation_history(ck, ctx, record)
    if publication and _bridge_operation_id(entry, operation) not in states:
        _bridge_publication_actor(ck, ctx, page["payload"]["head"], page["payload"]["actor"])
    inactive = page["kind"] == ".9-t027-budget"
    return {"origin": "captured-v415-supplement", "class": AUTHORITY_BRIDGE_ACTION, "request": request,
            "member": page["member"], "kind": page["kind"], "receipt_id": request["receipt_id"],
            "capture_verified": True, "permission_verified": True, "execution_authorized": not inactive,
            "enforcement": "inactive:no-Claude;no-pre-call-billing-limiter" if inactive else "guarded-consumer-required",
            "effect_observed": False, "counters_consumed": False, "verification_and_spend_limits_unchanged": True}


def authority_bridge_jobs(ck: ModuleType, ctx: RepoContext, record: dict, previous: list[dict]) -> list[dict]:
    """Observe only authenticated returned provider handles, through their fixed GET."""
    states = authority_bridge_operation_history(ck, ctx, record)
    receipts = {_amendment_digest(entry): entry for entry in authority_bridge_history(ck, ctx, record)}
    key = ck._secret(create=False)
    if key is None:
        raise MinorMalformed("bridge-job-observation-key-unavailable")
    jobs = []
    for row in states.values():
        if row["operation"] not in AUTHORITY_BRIDGE_HOST_OPERATIONS:
            continue
        source_process = _bridge_process_result(record, row, row["evidence"].get("process_result"))
        if isinstance(source_process, dict) and source_process.get("exit_code") is None:
            if (source_process.get("operation_id") != row["operation_id"] or source_process.get("run_nonce") != record["nonce"]
                    or source_process.get("command_sha256") != row["command_sha256"]):
                raise MinorMalformed("bridge-host-process-binding-invalid")
            import run_plan
            lifecycle = run_plan.observe_authority_process(source_process)
            if lifecycle.get("handle") != source_process.get("handle"):
                raise MinorMalformed("bridge-host-process-identity-unavailable")
            if row["operation"] != "green-merge":
                matched = row["state"] == "completed" and row["evidence"].get("effect_observed") is True
                active = lifecycle["state"] == "running"
                ended = lifecycle["state"] == "ended"
                status = "running" if active else "succeeded" if ended else "observation-timeout"
                detail = ("The original process identity is proved ended; command exit remains unknown."
                          if ended else lifecycle["reason"])
                detail += (" Matching hosting effect is independently verified." if matched
                           else " Hosting effect remains unverified; reconcile the same native operation read-only.")
                jobs.append({"id": "bridge:process:" + row["operation_id"], "name": "Hosting process observation",
                    "handle": source_process["handle"], "process": source_process.get("process"), "status": status,
                    "observed_at": lifecycle["observed_at"], "job_created_at": source_process.get("job_created_at"),
                    "resume_when": "Observe this exact process, then reconcile the same native operation read-only for its exact effect; never redispatch.",
                    "evidence": detail, "result_verified": ended, "exit_code": source_process["exit_code"],
                    "result_kind": "hosting-effect-observed" if matched else "process-ended-observed" if ended else "process-state-unverified",
                    "effect_receipt": {"operation_id": row["operation_id"], "proof_sha256": _amendment_digest(row["evidence"]["proof"])} if matched else None,
                    "native_bridge": {"receipt_id": row["receipt_id"], "operation_id": row["operation_id"]}})
                continue
            response = row["evidence"].get("host_response")
            response_observed = (isinstance(response, dict) and isinstance(response.get("body"), dict)
                                 and (row["evidence"].get("host_correlation") is not None or row["evidence"].get("effect_observed") is True
                                      or response["body"].get("status") == "failed"))
            status = "succeeded" if response_observed else "running" if lifecycle["state"] == "running" else "observation-timeout"
            detail = ("Verified complete captured hosting response; original process exit code remains unobserved; merge/effect not verified."
                      if response_observed else lifecycle["reason"])
            if not isinstance(source_process.get("handle"), str):
                raise MinorMalformed("bridge-host-process-handle-unavailable")
            jobs.append({"id": "bridge:process:" + row["operation_id"], "name": "Hosting response observation",
                         "handle": source_process["handle"], "process": source_process.get("process"), "status": status,
                         "observed_at": lifecycle["observed_at"], "job_created_at": source_process.get("job_created_at"),
                         "resume_when": "Observe this exact process, then reconcile the same native operation to read its complete retained response; never redispatch.",
                         "evidence": detail, "result_verified": response_observed,
                         "exit_code": source_process["exit_code"], "result_kind": "hosting-response-observed" if response_observed else "hosting-response-unverified",
                         "response_status": response["body"].get("status") if response_observed else None,
                         "response_receipt": {"path": response["path"], "sha256": response["sha256"], "operation_id": row["operation_id"], "command_sha256": row["command_sha256"]} if response_observed else None,
                         "native_bridge": {"receipt_id": row["receipt_id"], "operation_id": row["operation_id"]}})
        if row["operation"] != "green-merge":
            continue
        identity = row["evidence"].get("host_correlation")
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", identity):
            continue  # A reservation or accepted request without a real UUID is no live job.
        handle = "github-merge:" + identity
        endpoint = "/pulls/" + str(row["target"]["number"]) + "/merge-async/" + identity
        prior = next((job for job in previous if job.get("id") == "bridge:" + row["operation_id"] and job.get("handle") == handle
                      and job.get("native_bridge") == {"receipt_id": row["receipt_id"], "operation_id": row["operation_id"]}), {})
        attempted = ck._now()
        current = _bridge_api(ck, ctx, record, endpoint)
        provider_status = current.get("status") if isinstance(current, dict) else None
        if provider_status not in {"pending", "merged", "enqueued", "failed"}:
            current, provider_status = None, None
        if provider_status == "pending":
            details = current.get("details")
            if (not isinstance(details, dict) or details.get("uuid") != identity
                    or details.get("expected_head_sha") != row["target"]["head"] or details.get("merge_method") != "merge"
                    or details.get("merge_action") != "direct_merge" or details.get("bypass_rules") is not False):
                current, provider_status = None, None
        proof = _bridge_observe_effect(ck, ctx, record, receipts[row["receipt_id"]], "green-merge", row["target"]) if provider_status == "merged" else None
        status = "succeeded" if proof is not None else "failed" if provider_status == "failed" else "pending" if provider_status == "pending" else "observation-timeout"
        def cache_seal(value):
            return hmac.new(key, b"v415-bridge-job-observation\0" + approval_binding.canonical({"nonce": record["nonce"], "operation_id": row["operation_id"], "handle": handle, "observation": value}), hashlib.sha256).hexdigest()
        last = {"status": "unverified", "observed_at": row["at"]}
        cached = prior.get("provider_observation")
        if (isinstance(cached, dict) and isinstance(prior.get("provider_observation_hmac"), str)
                and hmac.compare_digest(prior["provider_observation_hmac"], cache_seal(cached))):
            last = copy.deepcopy(cached)
        elif isinstance(row["evidence"].get("host_observation"), dict):
            initial = row["evidence"]["host_observation"]
            if initial.get("status") in {"pending", "merged", "enqueued", "failed"}:
                last = {"status": initial["status"], "observed_at": row["at"], "sha256": _amendment_digest(initial)}
                if initial["status"] == "failed":
                    last.update(first_failure_sha256=last["sha256"], first_failure_at=row["at"])
        terminal_failed = last.get("status") == "failed" and bool(last.get("first_failure_sha256"))
        if current is not None:
            retained = {name: last[name] for name in ("first_failure_sha256", "first_failure_at", "effect_sha256") if name in last}
            if terminal_failed and provider_status != "failed":
                last = dict(last, sha256=_amendment_digest(current))
                status = "failed"
            else:
                last = {"status": provider_status, "observed_at": attempted, "sha256": _amendment_digest(current), **retained}
            if provider_status == "failed" and "first_failure_sha256" not in last:
                last.update(first_failure_sha256=last["sha256"], first_failure_at=attempted)
            if proof is not None:
                last["effect_sha256"] = _amendment_digest(proof)
        elif last.get("status") == "failed" and last.get("first_failure_sha256"):
            status = "failed"  # A final provider result cannot become another live job on an unavailable poll.
        elif last.get("status") == "merged" and last.get("effect_sha256"):
            status = "succeeded"
        if last.get("status") == "failed" and last.get("first_failure_sha256"):
            last.pop("last_conflicting_status", None)
            last["terminal_diagnostic"] = {"status": provider_status if current is not None else "unavailable",
                "sha256": _amendment_digest(current) if current is not None else None, "observed_at": attempted}
        observed_at = last["observed_at"]
        detail = ("Provider status " + str(provider_status) if current is not None else "Current provider observation unavailable; last verified provider status " + str(last["status"]))
        if status == "failed" and last.get("first_failure_sha256"):
            detail = "Retained verified terminal provider failure; matching final merge tree and parents remain unverified"
        elif provider_status in {"merged", "enqueued"} and proof is None:
            detail += "; matching final merge tree and parents are not verified"
        jobs.append({"id": "bridge:" + row["operation_id"], "name": "Maintenance merge", "handle": handle,
                     "url": "https://api.github.com/repos/" + record["repo"] + endpoint,
                     "status": status, "observed_at": observed_at, "observation_attempted_at": attempted,
                     "resume_when": "Poll the same returned UUID read-only and verify the exact PR merge tree and parents; never submit another merge request.",
                     "evidence": detail + "; GET repos/" + record["repo"] + endpoint,
                     "result_verified": status in {"succeeded", "failed"}, "provider_observation": last,
                     "provider_observation_hmac": cache_seal(last),
                     "native_bridge": {"receipt_id": row["receipt_id"], "operation_id": row["operation_id"]}})
    return jobs


def authority_bridge_host_failures(ck: ModuleType, ctx: RepoContext, record: dict,
                                  observed_jobs: list[dict] | None = None,
                                  previous_conditions: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """Expose verified failure or uncertainty, never an invented process, retry or task."""
    conditions, resolutions = [], []
    provider_jobs = {job["native_bridge"]["operation_id"]: job for job in (observed_jobs or [])
                     if isinstance(job.get("native_bridge"), dict) and job.get("id") == "bridge:" + str(job["native_bridge"].get("operation_id"))}
    states = authority_bridge_operation_history(ck, ctx, record)
    for row in states.values():
        if row["operation"] not in AUTHORITY_BRIDGE_HOST_OPERATIONS:
            continue
        response = row["evidence"].get("host_response")
        post_failed = (row["operation"] == "green-merge" and isinstance(response, dict)
                       and isinstance(response.get("body"), dict) and response["body"].get("status") == "failed")
        provider = provider_jobs.get(row["operation_id"], {})
        observation = provider.get("provider_observation", {})
        get_failed = (provider.get("native_bridge") == {"receipt_id": row["receipt_id"], "operation_id": row["operation_id"]}
                      and isinstance(observation, dict) and observation.get("first_failure_sha256"))
        def add_condition(identity, title, evidence, at, resume):
            conditions.append({"id": identity, "title": title, "observed_at": at, "evidence": evidence,
                "resume_when": resume, "native_bridge": {"receipt_id": row["receipt_id"], "operation_id": row["operation_id"]}})
            if row["state"] == "completed":
                resolutions.append({"condition_id": identity, "verified": True,
                    "evidence": "The same native operation now retains an independently verified matching effect; proof SHA256 " + _amendment_digest(row["evidence"]["proof"])})
        if post_failed or get_failed:
            failure_sha = response["sha256"] if post_failed else observation["first_failure_sha256"]
            failure_at = row["at"] if post_failed else observation["first_failure_at"]
            add_condition("bridge:failure:" + row["operation_id"], "Hosting reported failure; merge effect unverified",
                "Captured failed response SHA256 " + failure_sha + "; operation " + row["operation_id"] + "; this dispatch allowance remains spent.", failure_at,
                "Reconcile this exact operation read-only for a matching independently verified merge. Any new dispatch requires a separate exact genuine decision; this receipt grants no retry.")
        uncertain = row["state"] == "completed"
        if not uncertain and not (post_failed or get_failed) and not (row["operation"] == "green-merge" and row["evidence"].get("host_correlation")):
            source = _bridge_process_result(record, row, row["evidence"].get("process_result"))
            if source is None or source.get("exit_code") is not None:
                uncertain = True
            else:
                import run_plan
                uncertain = run_plan.observe_authority_process(source)["state"] == "ended"
        if uncertain:
            add_condition("bridge:effect:" + row["operation_id"], "Hosting effect remains unverified",
                "Reserved operation " + row["operation_id"] + "; command SHA256 " + row["command_sha256"] + "; no matching native effect proof is available until reconciliation.", row["at"],
                "Reconcile this exact operation read-only for its matching effect; never redispatch. Any new dispatch requires a separate exact genuine decision.")
    import run_plan
    prior_ids = {item["id"] for item in (previous_conditions or []) if isinstance(item, dict) and isinstance(item.get("id"), str)}
    for entry in authority_bridge_history(ck, ctx, record):
        operations = [operation for operation in AUTHORITY_BRIDGE_OPERATIONS[entry["page"]["kind"]]
                      if operation in AUTHORITY_BRIDGE_HOST_OPERATIONS]
        if not operations:
            continue
        reason = None
        if any(_bridge_operation_id(entry, operation) not in states for operation in operations):
            try:
                run_plan.require_authority_process_capability()
            except run_plan.RunnerError as exc:
                reason = str(exc)
        for operation in operations:
            identity = _bridge_operation_id(entry, operation)
            condition_id = "bridge:runtime:" + identity
            if (reason is None or identity in states) and condition_id not in prior_ids:
                continue
            conditions.append({"id": condition_id, "title": "Native hosting prerequisite unavailable",
                "observed_at": ck._now(), "evidence": "Python runtime " + sys.executable + "; prerequisite psutil; "
                    + (reason or "available or not required for this retained operation") + "; operation " + identity
                    + "; this prerequisite grants no dispatch or retry.",
                "resume_when": "Restore the declared observer prerequisite in the qualified native Python runtime within authorized installation scope, then use the same guarded consumer. Existing reserved operations reconcile read-only.",
                "native_bridge": {"receipt_id": _amendment_digest(entry), "operation_id": identity}})
            if reason is None or identity in states:
                resolutions.append({"condition_id": condition_id, "verified": True,
                    "evidence": "The native prerequisite is available, or this operation is already reserved and must only reconcile; no new permission or dispatch is inferred."})
    return conditions, resolutions


def authority_bridge_projection(ck: ModuleType, record: dict, version: str | None = None) -> list[dict]:
    """Only verified receipts enter reports; capture, enforcement and effect stay distinct."""
    key = ck._secret(create=False)
    if key is None or not hmac.compare_digest(str(record.get("approvals_hmac", "")), _sign(ck, record, key)):
        raise ck.MinorConflict("bridge-projection-unverified")
    ctx = getattr(record, "context", None) or ck.RepoContext(Path((record.get("implementation_controller") or {}).get("repo_root") or record["repo_root"]), ck.Budget(20))
    states = authority_bridge_operation_history(ck, ctx, record)
    def execution(entry):
        events = [event for event in states.values() if event["receipt_id"] == _amendment_digest(entry)]
        if any(event["state"] == "ambiguous" for event in events):
            return "ambiguous"
        if entry["page"]["kind"] == "maintenance-bootstrap-publication":
            observed = {event["operation"] for event in events}
            if "green-merge" in observed:
                return "merge observed"
            if "pr-create" in observed:
                return "PR observed; merge not observed"
            if "push" in observed:
                return "push observed; PR and merge not observed"
            return "not observed"
        if any(event["operation"] == "release-notes" for event in events):
            return "published notes verified"
        if any(event["operation"] == "prepare-release-notes" for event in events):
            return "prepared; release not observed"
        return "completed" if events else "not observed"
    def enforcement(entry):
        if entry["page"]["kind"] == ".9-t027-budget":
            return "inactive:no-Claude;no-pre-call-billing-limiter"
        if any(operation in AUTHORITY_BRIDGE_HOST_OPERATIONS and _bridge_operation_id(entry, operation) not in states
               for operation in AUTHORITY_BRIDGE_OPERATIONS[entry["page"]["kind"]]):
            import run_plan
            try:
                run_plan.require_authority_process_capability()
            except run_plan.RunnerError as exc:
                return "blocked:runtime:" + str(exc)
        if entry["page"]["kind"] == "maintenance-bootstrap-publication" and _bridge_operation_id(entry, "push") not in states:
            path = _bridge_preflight_path(record, entry, ctx)
            if path.exists():
                event = _execution_json(_bridge_read_bytes(path).decode("utf-8"))
                seal = event.pop("hmac", None)
                if (set(event) != {"receipt_id", "actor", "cli_sha256", "exit_code", "condition", "output_sha256", "next_action"}
                        or event["receipt_id"] != _amendment_digest(entry) or event["actor"] != entry["page"]["payload"]["actor"]
                        or event["condition"] not in {*_BRIDGE_ATTRIBUTION_FAILURES.values(), "preflight-unverified"}
                        or not isinstance(seal, str) or not hmac.compare_digest(seal, hmac.new(key, b"v415-bridge-preflight\0" + approval_binding.canonical(event), hashlib.sha256).hexdigest())):
                    raise MinorMalformed("bridge-preflight-diagnostic-unverified")
                return "blocked:attribution:" + event["condition"]
        return "guarded-consumer-required"
    return [{"receipt_id": _amendment_digest(entry), "kind": entry["page"]["kind"], "capture": "verified",
             "permission": "captured", "enforcement": enforcement(entry),
             "execution": execution(entry)}
            for entry in authority_bridge_history(ck, ctx, record) if version is None or entry["page"]["member"] == version]


@minor_writer
def cmd_supplement_v415_authority(ck: ModuleType, args: argparse.Namespace) -> int:
    ctx = repo_context(ck, args)
    record = _record_for_add_class(ck, ctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, ctx, args.minor, args, record, "supplement-v415-authority")
    if routed is not None:
        return routed
    value = _bridge_input(args.authority)
    for entry in authority_bridge_history(ck, ctx, record):
        if entry["page"]["kind"] == value["kind"]:
            if all(entry["page"]["payload"].get(key) == item for key, item in value["payload"].items()):
                print("ALREADY RECORDED " + value["kind"])
                return 0
            if value["kind"] != "maintenance-bootstrap-publication" or entry["page"]["payload"]["head"] == value["payload"]["head"]:
                raise ck.Malformed("bridge-kind-conflict")
    current_page = authority_bridge_page(ck, ctx, record, value)
    page = current_page
    # Only a sealed already-consumed round may retain its historical snapshot.
    # Every semantic bound and receipt-chain position must still equal a fresh page.
    historical_fields = {'record_sha256', 'owner_session', 'controller'}
    current_bounds = {key: item for key, item in current_page.items() if key not in historical_fields}
    candidates = [row for row in approval_binding.used_recovery_rounds(ck._runs_dir(), _round_key(ctx, args.minor), ck._secret(create=False))
                  if row.get('action') == AUTHORITY_BRIDGE_ACTION
                  and {key: item for key, item in row['page'].items() if key not in historical_fields} == current_bounds
                  and approval_binding.continuation_ancestor_valid(ck._runs_dir(), record, row.get('session'), record['session_id'])]
    if len(candidates) > 1:
        raise ck.MinorConflict('bridge-consumed-recovery-is-ambiguous')
    if candidates:
        page = candidates[0]['page']
    consumed = _consume(ck, ctx, args.minor, AUTHORITY_BRIDGE_ACTION, page, args.session, record["session_id"], text=args.text, recovery_record=record)
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if authority_bridge_page(ck, ctx, record, value) != current_page:
        return ck._refused("page-changed")
    entry = _bridge_accepted(ck, page, pending)
    record.setdefault("v415_authority_format", 1)
    record.setdefault("v415_authority_receipts", []).append(entry)
    record.setdefault("v415_publication_operations", [])
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["bridge_append"] = {"entry_sha256": _amendment_digest(entry), "record_sha256": record.loaded_sha256}
    try:
        ck._write_record(record.record_path, record)
    finally:
        active.pop("bridge_append", None)
    _finish_owner_recovery(ck, ctx, args.minor, record['session_id'], AUTHORITY_BRIDGE_ACTION)
    print("RECORDED " + value["kind"] + " (capture only; no action executed)")
    return 0


def check_authority_bridge_write(ck: ModuleType, ctx: RepoContext, previous: dict, record: dict) -> None:
    if not any(field in previous or field in record for field in AUTHORITY_BRIDGE_FIELDS):
        return
    old = previous.get("v415_authority_receipts", [])
    new = authority_bridge_history(ck, ctx, record)
    if (not isinstance(old, list) or new[:len(old)] != old or len(new) not in (len(old), len(old) + 1)):
        raise ck.MinorConflict("bridge-history-must-be-append-only")
    if len(new) > len(old):
        entry = new[-1]
        active = ck._MINOR_LEASE.get()
        if (not active or active.get("bridge_append") != {"entry_sha256": _amendment_digest(entry), "record_sha256": active["expected"]}):
            raise ck.MinorConflict("bridge-append-requires-consumed-lease")
        before, after = json.loads(approval_binding.canonical(previous)), json.loads(approval_binding.canonical(record))
        # The existing transport validator proves any single retained Codex decision append.
        for value in (before, after):
            for field in (*AUTHORITY_BRIDGE_FIELDS, "approvals_hmac"):
                value.pop(field, None)
            value.get("approvals", {}).pop("transcript_decisions", None)
        if before != after or record["v415_publication_operations"] != previous.get("v415_publication_operations", []):
            raise ck.MinorConflict("bridge-cannot-change-original-authority-or-operations")
        old_transport = previous.get("approvals", {}).get("transcript_decisions", [])
        new_transport = record.get("approvals", {}).get("transcript_decisions", [])
        if new_transport != old_transport:
            accepted = entry["accepted"]
            if (len(new_transport) != len(old_transport) + 1 or new_transport[:-1] != old_transport
                    or new_transport[-1].get("capture") != accepted["authorization_context"]
                    or new_transport[-1].get("action") != AUTHORITY_BRIDGE_ACTION
                    or new_transport[-1].get("page") != entry["page"]
                    or new_transport[-1].get("round_nonce") != accepted["round_nonce"]
                    or new_transport[-1].get("rendered_at") != accepted["rendered_at"]):
                raise ck.MinorConflict("bridge-transport-is-not-the-same-decision")
    elif previous.get("v415_authority_format") != record.get("v415_authority_format"):
        raise ck.MinorConflict("bridge-format-changed")
    authority_bridge_operation_history(ck, ctx, record)
    old_ops, new_ops = previous.get("v415_publication_operations", []), record["v415_publication_operations"]
    if new_ops[:len(old_ops)] != old_ops or len(new_ops) not in (len(old_ops), len(old_ops) + 1):
        raise ck.MinorConflict("bridge-operations-must-be-append-only")
    if len(new_ops) > len(old_ops):
        active = ck._MINOR_LEASE.get()
        if not active or active.get("bridge_operation_append") != _amendment_digest(new_ops[-1]):
            raise ck.MinorConflict("bridge-operation-needs-its-winning-native-lease")
        before = {key: value for key, value in previous.items() if key not in {"v415_publication_operations", "approvals_hmac"}}
        after = {key: value for key, value in record.items() if key not in {"v415_publication_operations", "approvals_hmac"}}
        if before != after:
            raise ck.MinorConflict("bridge-operation-cannot-change-other-authority")


T027_ACTION = "defer-t027-unmeasured"
T027_DISPOSITION_PROTOCOL = 1
T027_FIELD = "v415_t027_unmeasured"
_T027_DECLARATION = next(row for row in _DECLARED_MEMBER_ROWS if "unmeasured_task" in row)
T027_MEMBER = _T027_DECLARATION["unmeasured_task"]["member"]
T027_TASK = _T027_DECLARATION["unmeasured_task"]["task"]
T027_BRANCH = _T027_DECLARATION["unmeasured_task"]["source_branch"]
T027_PLAN = _T027_DECLARATION["plan_path"]
T027_PLAN_HASH = _T027_DECLARATION["plan_sha256"]
T027_EVIDENCE = _T027_DECLARATION["unmeasured_task"]["evidence_path"]
T027_LEDGER = "docs/releases/v4/v4.15/known-gaps.md"
T027_TITLE = _T027_DECLARATION["unmeasured_task"]["title"]
T027_EVIDENCE_TEXT = _T027_DECLARATION["unmeasured_task"]["evidence_text"]
T027_GAP_BODY = _T027_DECLARATION["unmeasured_task"]["gap_body"]
_T027_PAGE_FIELDS = {"action", "scope", "member", "task", "repo", "plan_path", "plan_sha256",
                     "task_sha256", "record_nonce", "record_sha256", "owner_session", "controller",
                     "push_remote_url", "source_branch", "target_branch", "integration_head",
                     "source_commit", "evidence_path", "evidence_sha256", "gap", "spend_caps",
                     "outcome", "claude_sessions", "paid_use_authorized"}


def _t027_text(text: str) -> str:
    return text.replace("\r\n", "\n").strip() + "\n"


def _t027_hash(text: str) -> str:
    return hashlib.sha256(_t027_text(text).encode("utf-8")).hexdigest()


def _t027_member(record: dict) -> dict | None:
    if record.get("scope") == "member":
        return record if record.get("version") == T027_MEMBER else None
    return next((member for member in _all_members(record) if isinstance(member, dict) and member.get("version") == T027_MEMBER), None)


def _t027_identity(record: dict, member: dict | None) -> bool:
    if not member or record.get("minor") != "v4.15" or record.get("repo") != "bendourthe/Nexus-Hub":
        return False
    archived = member.get("archived") or {}
    if not isinstance(archived, dict):
        return False
    original_path = archived.get("from") or member.get("plan_path")
    original_hash = archived.get("original_sha256") or member.get("plan_sha256")
    approvals = member.get("approvals") or {}
    if not isinstance(approvals, dict):
        return False
    return (original_path == T027_PLAN and original_hash == T027_PLAN_HASH
            and (member.get("source_branch") or approvals.get("source_branch")) == T027_BRANCH
            and (member.get("target_branch") or approvals.get("target_branch")) == "develop")


def _t027_blob(ctx: RepoContext, commit: str, path: str) -> str:
    mode = ctx._git_out("ls-tree", commit, "--", path)
    if not mode.startswith("100644 blob ") or mode.split("\t", 1)[-1] != path:
        raise MinorMalformed("t027-proof-not-regular")
    rc, text = ctx.run([ctx.git, "-C", str(ctx.root), "show", f"{commit}:{path}"])
    if rc != 0 or len(text) > 1_048_576:
        raise MinorMalformed("t027-proof-unreadable")
    return text


def _t027_gap_item(text: str, gid: str) -> GapItem:
    items, problems = parse_ledger_full(text)
    found = [item for item in items if item.gid == gid]
    if (problems or len(found) != 1 or found[0].state != "open"
            or section_version(found[0].section) != T027_MEMBER
            or found[0].title.lstrip(": ") != T027_TITLE or _t027_text(found[0].body) != _t027_text(T027_GAP_BODY)):
        raise MinorMalformed("t027-gap-not-exact")
    return found[0]


def _t027_committed_inputs(ck: ModuleType, ctx: RepoContext, page: dict) -> None:
    commit = page["source_commit"]
    plan = _t027_blob(ctx, commit, T027_PLAN)
    if ck.plan_hash_text(plan) != T027_PLAN_HASH:
        raise MinorMalformed("t027-plan-changed")
    tasks = [(tid, mark.lower() == "x") for mark, tid, _rest in ck.TASK_RE.findall(plan) if tid == "T027"]
    if tasks != [("T027", False)]:
        raise MinorMalformed("t027-must-remain-unchecked")
    block = ck._conditional_blocks(plan).get("T027", "")
    if not block or _t027_hash(block) != page["task_sha256"]:
        raise MinorMalformed("t027-task-changed")
    evidence = _t027_blob(ctx, commit, T027_EVIDENCE)
    if _t027_text(evidence) != _t027_text(T027_EVIDENCE_TEXT) or _t027_hash(evidence) != page["evidence_sha256"]:
        raise MinorMalformed("t027-evidence-not-unmeasured")
    item = _t027_gap_item(_t027_blob(ctx, commit, T027_LEDGER), page["gap"]["id"].split("#")[1])
    if _t027_hash(item.body) != page["gap"]["body_sha256"]:
        raise MinorMalformed("t027-gap-changed")


def t027_entry_valid(ck: ModuleType, ctx: RepoContext, record: dict) -> bool:
    """Validate immutable decision provenance without freezing later session/controller state."""
    try:
        entry = record[T027_FIELD]
        if not isinstance(entry, dict) or set(entry) != {"format", "page", "accepted"} or type(entry["format"]) is not int or entry["format"] != 1:
            return False
        page, accepted = entry["page"], entry["accepted"]
        if (not isinstance(page, dict) or set(page) != _T027_PAGE_FIELDS
                or page["action"] != T027_ACTION or page["scope"] != {"kind": "minor", "minor": "v4.15"}
                or page["member"] != T027_MEMBER or page["task"] != "T027"
                or page["repo"] != "bendourthe/Nexus-Hub" or page["plan_path"] != T027_PLAN
                or page["plan_sha256"] != T027_PLAN_HASH or page["record_nonce"] != record.get("nonce")
                or not _t027_identity(record, _t027_member(record))
                or page["source_branch"] != T027_BRANCH or page["target_branch"] != "develop"
                or page["evidence_path"] != T027_EVIDENCE or page["outcome"] != "unmeasured"
                or page["claude_sessions"] != "prohibited" or page["paid_use_authorized"] is not False
                or not isinstance(page["spend_caps"], dict)
                or page["spend_caps"] != ((record.get("approvals") or {}).get("spend_caps") or {})
                or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
                or not isinstance(page["owner_session"], str) or not page["owner_session"]
                or not isinstance(page["push_remote_url"], str) or not page["push_remote_url"]):
            return False
        approval_page._caps({"spend_caps": page["spend_caps"]})
        gap = page["gap"]
        if (not isinstance(gap, dict) or set(gap) != {"id", "body_sha256", "migration_reason", "target_version"}
                or not re.fullmatch(r"v4\.15#DF-[1-9]\d*", str(gap["id"]))
                or gap["body_sha256"] != _t027_hash(T027_GAP_BODY)
                or gap["migration_reason"] != "user-deferred" or gap["target_version"] != "v4.16.0"):
            return False
        for name in ("task_sha256", "record_sha256", "evidence_sha256"):
            if not re.fullmatch(r"[0-9a-f]{64}", str(page[name])):
                return False
        for name in ("source_commit", "integration_head"):
            if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(page[name])):
                return False
        fields = {"at", "page_sha256", "round_nonce", "code", "rendered_at", "text", "allow_short_reply", "authorization_context"}
        if (not isinstance(accepted, dict) or set(accepted) != fields or type(accepted["allow_short_reply"]) is not bool
                or ck._parse_time(accepted["at"]) is None):
            return False
        key = ck._secret(create=False)
        if (key is None or accepted["page_sha256"] != _amendment_digest(page)
                or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))
                or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])):
            return False
        allowed = {approval_page.plain_line(T027_ACTION, "v4.15", accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        context = accepted["authorization_context"]
        if (accepted["text"] not in allowed or not isinstance(context, dict)
                or context.get("session_id") != page["owner_session"]
                or context.get("prompt_sha256") != approval_binding.digest(accepted["text"])
                or not approval_binding.consumed_capture_valid(ck._runs_dir(), context, accepted["rendered_at"])):
            return False
        _t027_committed_inputs(ck, ctx, page)
        return True
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, approval_page.PageError):
        return False


def t027_page(ck: ModuleType, rctx: RepoContext, record: dict, token: str, version: str, gid: str) -> dict:
    member = _t027_member(record)
    if token != "v4.15" or version != T027_MEMBER or not _t027_identity(record, member):
        raise ck.Malformed("t027-wrong-scope")
    if not isinstance(gid, str) or not re.fullmatch(r"DF-[1-9]\d*", gid):
        raise ck.Malformed("t027-needs-exact-df-id")
    if T027_FIELD in record:
        raise ck.Malformed("t027-already-recorded")
    if not _controller_valid(rctx, record) or not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("t027-controller-unverified")
    if ck._approved_remote_status(rctx, ck.project(record, version)) != "met":
        raise ck.Malformed("t027-route-unverified")
    worker, status, _retired = _worker_context(ck, rctx, record, member, rctx.budget, canonical_merged=False)
    if worker is None or status != "met":
        raise ck.Malformed("t027-worker-unverified")
    commit = worker._git_out("rev-parse", "HEAD")
    integration = _integration_ref(rctx, "develop")
    head = rctx._git_out("rev-parse", integration) if integration else ""
    if not head or _ancestor(worker, head, commit) != "met":
        raise ck.Malformed("t027-base-not-refreshed")
    if worker._git_out("status", "--porcelain", "--", T027_PLAN, T027_EVIDENCE, T027_LEDGER):
        raise ck.Malformed("t027-uncommitted-proof")
    for path in (T027_PLAN, T027_EVIDENCE, T027_LEDGER):
        blob = _t027_blob(worker, commit, path)
        current = worker.root / path
        if current.is_symlink() or current.resolve() != current or _t027_text(current.read_text(encoding="utf-8")) != _t027_text(blob):
            raise ck.Malformed("t027-uncommitted-proof")
    plan = _t027_blob(worker, commit, T027_PLAN)
    caps = ((record.get("approvals") or {}).get("spend_caps") or {})
    page = {"action": T027_ACTION, "scope": {"kind": "minor", "minor": token}, "member": version,
            "task": "T027", "repo": record["repo"], "plan_path": T027_PLAN, "plan_sha256": T027_PLAN_HASH,
            "task_sha256": _t027_hash(ck._conditional_blocks(plan).get("T027", "")), "record_nonce": record["nonce"],
            "record_sha256": record.loaded_sha256, "owner_session": record["session_id"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "push_remote_url": record["approvals"]["push_remote_url"],
            "source_branch": member["source_branch"], "target_branch": "develop", "integration_head": head,
            "source_commit": commit, "evidence_path": T027_EVIDENCE, "evidence_sha256": _t027_hash(T027_EVIDENCE_TEXT),
            "gap": {"id": "v4.15#" + gid, "body_sha256": _t027_hash(T027_GAP_BODY),
                    "migration_reason": "user-deferred", "target_version": "v4.16.0"},
            "spend_caps": caps, "outcome": "unmeasured", "claude_sessions": "prohibited", "paid_use_authorized": False}
    try:
        approval_page._caps({"spend_caps": caps})
    except approval_page.PageError as exc:
        raise ck.Malformed(str(exc)) from exc
    _t027_committed_inputs(ck, worker, page)
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    return page


@minor_writer
def cmd_defer_t027(ck: ModuleType, args: argparse.Namespace) -> int:
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    if T027_FIELD in record:
        entry = record[T027_FIELD]
        if (args.minor == "v4.15" and args.member == T027_MEMBER
                and entry["page"]["gap"]["id"] == "v4.15#" + args.gap and t027_entry_valid(ck, rctx, record)):
            print(f"ALREADY RECORDED {T027_MEMBER} T027 unmeasured")
            return 0
        raise ck.Malformed("t027-disposition-conflict")
    routed = _mode_stop_route(ck, rctx, args.minor, args, record, "defer-t027-unmeasured")
    if routed is not None:
        return routed
    page = t027_page(ck, rctx, record, args.minor, args.member, args.gap)
    consumed = _consume(ck, rctx, args.minor, T027_ACTION, page, args.session, record["session_id"], text=args.text)
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if t027_page(ck, rctx, record, args.minor, args.member, args.gap) != page:
        return ck._refused("page-changed")
    entry = {"format": 1, "page": page, "accepted": {"at": ck._now(), "page_sha256": _amendment_digest(page),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    record[T027_FIELD] = entry
    retain = getattr(approval_binding, "retain_transcript_decision", None)
    if callable(retain):
        retain(record, pending)
    elif (pending.get("capture") or {}).get("origin") == "codex-host-transcript":
        raise ck.MinorConflict("transcript-consumer-incompatible")
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    lease = ck._MINOR_LEASE.get()
    lease["t027_append"] = {"entry_sha256": _amendment_digest(entry), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record.record_path, record)
    finally:
        lease.pop("t027_append", None)
    print(f"RECORDED {T027_MEMBER} T027 deferred (unmeasured; no spending)")
    return 0


def check_t027_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    old, new = previous.get(T027_FIELD), record.get(T027_FIELD)
    if T027_FIELD in previous:
        if new != old or not t027_entry_valid(ck, rctx, record):
            raise ck.MinorConflict("t027-history-changed")
        return
    if T027_FIELD not in record:
        return
    lease = ck._MINOR_LEASE.get()
    if not isinstance(new, dict) or not isinstance(new.get("page"), dict):
        raise ck.MinorConflict("t027-append-not-captured")
    grant = {"entry_sha256": _amendment_digest(new), "record_sha256": new["page"].get("record_sha256")}
    old_core = json.loads(approval_binding.canonical(previous))
    new_core = json.loads(approval_binding.canonical(record))
    old_approvals, new_approvals = old_core.get("approvals", {}), new_core.get("approvals", {})
    old_transport = old_approvals.get("transcript_decisions", [])
    new_transport = new_approvals.get("transcript_decisions", [])
    if old_transport != new_transport:
        validate = getattr(approval_binding, "check_continuation_write", None)
        if not callable(validate):
            raise ck.MinorConflict("transcript-consumer-incompatible")
        validate(ck._runs_dir(), previous, record)
        accepted = new.get("accepted") or {}
        if (not isinstance(old_transport, list) or not isinstance(new_transport, list)
                or len(new_transport) != len(old_transport) + 1 or new_transport[:-1] != old_transport
                or not isinstance(new_transport[-1], dict)
                or new_transport[-1].get("capture") != accepted.get("authorization_context")
                or (accepted.get("authorization_context") or {}).get("origin") != "codex-host-transcript"
                or new_transport[-1].get("action") != T027_ACTION
                or new_transport[-1].get("page") != new["page"]
                or new_transport[-1].get("round_nonce") != accepted.get("round_nonce")
                or new_transport[-1].get("rendered_at") != accepted.get("rendered_at")):
            raise ck.MinorConflict("t027-transport-not-the-same-decision")
        if "transcript_decisions" in old_approvals:
            new_approvals["transcript_decisions"] = old_transport
        else:
            new_approvals.pop("transcript_decisions", None)
    for value in (old_core, new_core):
        value.pop(T027_FIELD, None)
        value.pop("approvals_hmac", None)
    if (not lease or lease.get("t027_append") != grant or lease["expected"] != grant["record_sha256"]
            or old_core != new_core or not t027_entry_valid(ck, rctx, record)):
        raise ck.MinorConflict("t027-append-not-captured")


def t027_task_deferred(ck: ModuleType, ctx: RepoContext, record: dict | None, *, task_id: str | None = None) -> bool:
    if task_id is not None and task_id != T027_TASK:
        return False
    if not record or record.get("scope") != "member" or record.get("version") != T027_MEMBER or ctx.version != T027_MEMBER:
        return False
    if not ctx.plan_hash_matches(record.get("plan_sha256")):
        return False
    if not t027_entry_valid(ck, ctx, record) or any(checked for tid, checked, _path in ctx.tasks if tid == "T027"):
        return False
    try:
        evidence = ctx.version_dir / "development" / Path(T027_EVIDENCE).name
        if (evidence.is_symlink() or not evidence.is_file()
                or _t027_text(evidence.read_text(encoding="utf-8")) != _t027_text(T027_EVIDENCE_TEXT)
                or _t027_text(_t027_blob(ctx, "HEAD", evidence.relative_to(ctx.root).as_posix())) != _t027_text(T027_EVIDENCE_TEXT)
                or _ancestor(ctx, record[T027_FIELD]["page"]["source_commit"], "HEAD") != "met"):
            return False
        gaps = ck._gaps_ledger(ctx, record)
        if gaps is None or not gaps.is_file():
            return False
        gid = record[T027_FIELD]["page"]["gap"]["id"].split("#")[1]
        text = gaps.read_text(encoding="utf-8")
        items, problems = parse_ledger_full(text)
        found = [item for item in items if item.gid == gid]
        if problems or len(found) != 1:
            return False
        if found[0].state == "open":
            return _t027_gap_item(text, gid).gid == gid
        ledgers, unreadable = load_ledgers(ctx.root)
        ledger = next((item for item in ledgers if item.path == gaps.resolve()), None)
        return (not unreadable and ledger is not None and found[0].state == "migrated"
                and verify_migration(ctx, record, "v4.15", ledgers, ledger, found[0])[0] == "met")
    except (OSError, ValueError, MinorMalformed):
        return False


def t027_gap_grant(ck: ModuleType, ctx: RepoContext, record: dict | None, pid: str, current: GapItem | None) -> bool:
    if not record or T027_FIELD not in record or record[T027_FIELD]["page"]["gap"]["id"] != pid:
        return False
    if not t027_entry_valid(ck, ctx, record):
        return False
    return (current is not None and current.state in {"open", "migrated"}
            and MIGRATED_RE.sub("", current.title).lstrip(": ") == T027_TITLE
            and _t027_text(current.body) == _t027_text(T027_GAP_BODY))


def t027_gap_open(ck: ModuleType, ctx: RepoContext, record: dict) -> bool:
    """Whether gaps.version already counts this exact accepted trial gap."""
    try:
        path = ck._gaps_ledger(ctx, record)
        if path is None:
            return False
        gid = record[T027_FIELD]["page"]["gap"]["id"].split("#")[1]
        _t027_gap_item(path.read_text(encoding="utf-8"), gid)
        return True
    except (KeyError, OSError, ValueError, MinorMalformed):
        return False


# Fixed checkpoint adoption: existing bytes are accepted now, never authorized retroactively.
CHECKPOINT_PROTOCOL = 1
CHECKPOINT_ACTION = "reconcile-member-checkpoint"
CHECKPOINT_FIELD = "member_checkpoint_reconciliations"
_CHECKPOINT_RULE = _T027_DECLARATION
CHECKPOINT_FUTURE = "catalog/skills/ai-development/model-prompting-research/SKILL.md"
CHECKPOINT_EXCEPTIONS = frozenset((
    "docs/handbooks/_sources/distribution/evidence.json", "docs/handbooks/_sources/overview/evidence.json",
    _EVIDENCE + f"{T027_MEMBER}-coordinator-deltas.md",
    "tests/integrations/test_copilot_hermes_native.py", "tests/integrations/test_kimi_native.py"))
_CHECKPOINT_FIELDS = {"action", "scope", "record_nonce", "record_sha256", "repo", "member", "plan_sha256",
    "owner_session", "controller", "original_sha256", "original_state", "worker", "head", "tree", "base", "integration_tip",
    "original_start", "original_base", "contribution", "checkpoint_rows", "remaining_uncovered", "prospective"}


def _checkpoint_original(member: dict) -> dict:
    return {"implementation": member.get("implementation"),
            "plan_path": member.get("plan_path"), "plan_sha256": member.get("plan_sha256"),
            "source_branch": member.get("source_branch"), "target_branch": member.get("target_branch"),
            "read_corrections": member.get(_READ_CORRECTION_FIELD, []),
            "coordinator_paths": member.get("coordinator_paths", []),
            "initial_authority": member.get("approvals", {})}


def _checkpoint_original_valid(ck: ModuleType, ctx: RepoContext, record: dict, member: dict, frozen: dict) -> bool:
    current = _checkpoint_original(member)
    if not isinstance(frozen, dict) or set(frozen) != set(current):
        return False
    if any(current[key] != frozen[key] for key in ("plan_path", "plan_sha256")):
        witness = getattr(record, "checkpoint_parent", record) if record.get("scope") == "member" else record
        archived = member.get("archived")
        if (not isinstance(archived, dict) or archived.get("from") != frozen["plan_path"]
                or archived.get("original_sha256") != frozen["plan_sha256"]
                or frozen["plan_path"] not in ck.archived_plan_origins(str(current["plan_path"]))):
            return False
        plans = [plan for plan in scan_plans(ctx.root, *parse_minor(ck, str(record["minor"])))
                 if plan.version == member.get("version") and plan.rel == current["plan_path"]]
        if len(plans) != 1:
            return False
        close_commit = archived.get("close_commit")
        if (not isinstance(close_commit, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", close_commit)
                or _ancestor(ctx, close_commit, "HEAD") != "met"
                or ck.plan_hash_text(_t027_blob(ctx, close_commit, plans[0].rel)) != current["plan_sha256"]):
            return False
        rc, original_entry = ctx.run([ctx.git, "-C", str(ctx.root), "ls-tree", close_commit, "--", frozen["plan_path"]])
        if rc or original_entry:
            return False
        original = _signed_original_plan(ctx, witness, member, plans[0], ck)
        archived_context = ck.Context(str(ctx.root / plans[0].rel), ctx.budget)
        if (original is None or original.rel != frozen["plan_path"]
                or ck.plan_hash_text(original.text) != frozen["plan_sha256"]
                or not archived_context.plan_hash_matches(frozen["plan_sha256"])):
            return False
        current["plan_path"], current["plan_sha256"] = frozen["plan_path"], frozen["plan_sha256"]
    for key in ("implementation", "plan_path", "plan_sha256", "source_branch", "target_branch"):
        if current[key] != frozen[key]:
            return False
    for key in ("read_corrections", "coordinator_paths"):
        if not isinstance(frozen[key], list) or not isinstance(current[key], list) or current[key][:len(frozen[key])] != frozen[key]:
            return False
    if not isinstance(frozen["initial_authority"], dict) or not isinstance(current["initial_authority"], dict):
        return False
    for key, value in frozen["initial_authority"].items():
        actual = current["initial_authority"].get(key)
        if isinstance(value, list):
            if not isinstance(actual, list) or actual[:len(value)] != value:
                return False
        elif actual != value:
            return False
    return True


class CheckpointMemberView(dict):
    """Ephemeral view; its authenticated parent is never supplied through serialized state."""


def checkpoint_projected_view(parent: dict, member: dict, view: dict) -> dict:
    if CHECKPOINT_FIELD not in parent or member.get("version") != T027_MEMBER:
        return view
    result = CheckpointMemberView(view)
    result.checkpoint_parent = parent
    return result


def _checkpoint_parent_member(ck: ModuleType, record: dict) -> dict | None:
    if record.get("scope") != "member":
        return _t027_member(record)
    if not isinstance(record, CheckpointMemberView):
        return None
    parent = getattr(record, "checkpoint_parent", None)
    key = ck._secret(create=False)
    if (not isinstance(parent, dict) or key is None or parent.get("nonce") != record.get("nonce")
            or not hmac.compare_digest(str(parent.get("approvals_hmac", "")), _sign(ck, parent, key))
            or parent.get(CHECKPOINT_FIELD) != record.get(CHECKPOINT_FIELD)):
        return None
    member = _t027_member(parent)
    if member != record.get("checkpoint_member"):
        return None
    return member


def _checkpoint_worker(ck: ModuleType, rctx: RepoContext, record: dict, member: dict):
    """Authenticate only identity; an existing invalid checkpoint must not hide the worker."""
    implementation = member.get("implementation")
    if not _controller_valid(rctx, record) or not isinstance(implementation, dict):
        raise MinorMalformed("checkpoint-worker-unverified")
    required = {"base_head", "worktree", "branch", "depends_on", "read_paths", "write_paths", "started"}
    if set(implementation) != required or implementation["branch"] != member["source_branch"]:
        raise MinorMalformed("checkpoint-worker-unverified")
    raw = Path(implementation["worktree"])
    worker_root = raw.resolve(strict=True)
    if (not raw.is_absolute() or raw != worker_root or worker_root == rctx.root
            or any(p.is_symlink() or getattr(p.lstat(), "st_file_attributes", 0) & 0x400 for p in (raw, *raw.parents))
            or _common_dir(rctx, worker_root) != _common_dir(rctx, rctx.root)):
        raise MinorMalformed("checkpoint-worker-unverified")
    rc, listing = rctx.run([rctx.git, "-C", str(rctx.root), "worktree", "list", "--porcelain", "-z"])
    registered = [block.split("\0")[0][9:] for block in listing.split("\0\0") if block.startswith("worktree ")]
    if rc or str(worker_root).replace(chr(92), "/").casefold() not in {p.replace(chr(92), "/").casefold() for p in registered}:
        raise MinorMalformed("checkpoint-worker-unregistered")
    rc, branch = rctx.run([rctx.git, "-C", str(worker_root), "symbolic-ref", "--quiet", "--short", "HEAD"])
    if rc or branch.strip() != member["source_branch"]:
        raise MinorMalformed("checkpoint-worker-branch-changed")
    claims = {key: implementation[key] for key in ("depends_on", "read_paths", "write_paths")}
    if _claims(rctx, record["minor"], worker_root, claims, ck=ck, record=record, member=member) != claims:
        raise MinorMalformed("checkpoint-worker-claims-changed")
    ctx = ck.Context(str(worker_root / T027_PLAN), rctx.budget)
    if (ctx.plan_hash() != T027_PLAN_HASH
            or _ancestor(ctx, record["start_head"], implementation["base_head"]) != "met"):
        raise MinorMalformed("checkpoint-worker-plan-changed")
    return ctx


def _checkpoint_rows(ctx: RepoContext, base: str, head: str) -> list[list[str]]:
    rc, raw = ctx.run([ctx.git, "-C", str(ctx.root), "diff", "--raw", "--no-abbrev", "--no-renames", "-z", base, head, "--"])
    if rc:
        raise ObservationUnavailable("checkpoint-diff-unavailable")
    pieces = raw.split("\0")
    if not pieces or pieces[-1] != "" or len(pieces) % 2 != 1:
        raise MinorMalformed("checkpoint-diff-invalid")
    rows, seen = [], set()
    for i in range(0, len(pieces) - 1, 2):
        metadata, path = pieces[i:i + 2]
        fields = metadata.removeprefix(":").split()
        _literal_path(ctx.root, path)
        if (not metadata.startswith(":") or len(fields) != 5 or fields[4] not in {"A", "M", "D"}
                or path.casefold() in seen or path.endswith("/")
                or any(mode not in {"000000", "100644", "100755"} for mode in fields[:2])
                or any(not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", blob) for blob in fields[2:4])):
            raise MinorMalformed("checkpoint-nonregular-contribution")
        seen.add(path.casefold())
        rows.append([path, *fields])
    return sorted(rows)


def _checkpoint_base(ctx: RepoContext, member: dict, integration: str) -> str:
    original = member.get("start_head") or member["implementation"]["base_head"]
    base = ctx._git_out("merge-base", "HEAD", integration)
    if (not base or _ancestor(ctx, member["implementation"]["base_head"], base) != "met"
            or _ancestor(ctx, original, base) != "met" or _ancestor(ctx, base, "HEAD") != "met"):
        raise MinorMalformed("checkpoint-comparison-base-unverified")
    return base


def _checkpoint_eligible(ctx: RepoContext, path: str, plan: str) -> bool:
    # The five exceptions relax only plan-literal matching, never normalization or protection.
    _literal_path(ctx.root, path)
    if (_sensitive_write(ctx, path, []) or path.startswith("catalog/hooks/") or _coordinator_name(path)
            or any(_overlap(path, p) for p in _coordinator_paths(ctx, "v4.15", []))):
        return False
    if path in CHECKPOINT_EXCEPTIONS:
        return True
    return any(_overlap(path, claim) for claim in _plan_declared_write_paths(plan))


def checkpoint_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                    version: str, head: str, scope: object) -> dict:
    try:
        return _checkpoint_page(ck, rctx, token, record, version, head, scope)
    except MinorMalformed as exc:
        raise ck.Malformed(str(exc)) from None
    except OSError as exc:
        raise ObservationUnavailable("checkpoint.observation") from exc


def _checkpoint_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                     version: str, head: str, scope: object) -> dict:
    member = next((m for m in ordered_members(record) if m.get("version") == version), None)
    if (token != "v4.15" or not member or not _t027_identity(record, member) or member.get("archived")
            or scope != {"write_paths": [CHECKPOINT_FUTURE]} or not isinstance(member.get("implementation"), dict)):
        raise ck.Malformed("checkpoint-outside-fixed-scope")
    if CHECKPOINT_FIELD in record and not checkpoint_entry_valid(ck, rctx, record):
        raise ck.MinorConflict("checkpoint-history-invalid")
    if not isinstance(record, ck.MinorSnapshot) or hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("checkpoint-record-changed")
    if ck._approved_remote_status(rctx, ck.project(record, version)) != "met":
        raise ck.Malformed("checkpoint-route-unverified")
    state, _merge = _merge_commit(ck, rctx, record["repo"], member["source_branch"])
    if state != "not-merged":
        raise ck.Malformed("checkpoint-publication-unverified")
    worker = _checkpoint_worker(ck, rctx, record, member)
    if (worker._git_out("rev-parse", "HEAD") != head
            or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(head))):
        raise ck.Malformed("checkpoint-head-changed")
    rc, dirty = worker.run([worker.git, "-C", str(worker.root), "status", "--porcelain", "--untracked-files=all"])
    if rc or dirty or not v415_index_flags_visible(worker):
        raise ck.Malformed("checkpoint-worker-not-clean")
    integration = _integration_ref(rctx, member["target_branch"])
    tip = rctx._git_out("rev-parse", "--verify", str(integration) + "^{commit}") if integration else ""
    if not tip:
        raise ck.Malformed("checkpoint-integration-unavailable")
    base = _checkpoint_base(worker, member, tip)
    plan = _t027_blob(worker, head, T027_PLAN)
    if ck.plan_hash_text(plan) != T027_PLAN_HASH:
        raise ck.Malformed("checkpoint-plan-changed")
    contribution = _checkpoint_rows(worker, base, head)
    claims = [*member["implementation"]["write_paths"],
              *(member.get("coordinator_paths", []) if member.get("start_head") else []),
              *_permitted_implementation_writes(ck, record, member)]
    uncovered = [row for row in contribution if not any(_overlap(row[0], p) for p in claims)]
    remaining = [row for row in uncovered if row[0] == ".claude-plugin/plugin.json"]
    rows = [row for row in uncovered if row not in remaining]
    if (not rows or len(rows) > 40 or sum(row[0] not in CHECKPOINT_EXCEPTIONS for row in rows) > 35
            or any(not _checkpoint_eligible(worker, row[0], plan) for row in rows)):
        raise ck.Malformed("checkpoint-uncovered-outside-bounds")
    if _coordinator_conflict(ck, rctx, record, member, [*(row[0] for row in rows), CHECKPOINT_FUTURE], tip):
        raise ck.Malformed("checkpoint-active-conflict")
    return {"action": CHECKPOINT_ACTION, "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "record_sha256": record.loaded_sha256,
            "repo": record["repo"], "member": version, "plan_sha256": member["plan_sha256"],
            "owner_session": record["session_id"], "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "original_sha256": _amendment_digest(_checkpoint_original(member)), "original_state": _checkpoint_original(member), "worker": str(worker.root), "head": head,
            "tree": worker._git_out("rev-parse", head + "^{tree}"), "base": base, "integration_tip": tip,
            "original_start": member.get("start_head"), "original_base": member["implementation"]["base_head"],
            "contribution": contribution, "checkpoint_rows": rows, "remaining_uncovered": remaining,
            "prospective": [CHECKPOINT_FUTURE]}


def checkpoint_entry_valid(ck: ModuleType, ctx: RepoContext, record: dict) -> bool:
    if CHECKPOINT_FIELD not in record:
        return True
    entries = record[CHECKPOINT_FIELD]
    if not isinstance(entries, list) or not entries or not all(_checkpoint_entry_valid(ck, ctx, record, entry) for entry in entries):
        return False
    identities = [(entry["accepted"]["authorization_context"]["session_id"], entry["accepted"]["authorization_context"]["event_id"]) for entry in entries]
    return len(set(identities)) == len(identities)


def _checkpoint_entry_valid(ck: ModuleType, ctx: RepoContext, record: dict, entry: object) -> bool:
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        member = _checkpoint_parent_member(ck, record)
        if (not isinstance(page, dict) or set(page) != _CHECKPOINT_FIELDS or not member
                or not _t027_identity(record, member) or page["member"] != T027_MEMBER
                or page["action"] != CHECKPOINT_ACTION or page["scope"] != {"kind": "minor", "minor": "v4.15"}
                or page["record_nonce"] != record.get("nonce") or page["repo"] != record["repo"]
                or page["plan_sha256"] != T027_PLAN_HASH or (page["original_sha256"] != _amendment_digest(page["original_state"]) or not _checkpoint_original_valid(ck, ctx, record, member, page["original_state"]))
                or page["worker"] != member["implementation"]["worktree"]
                or page["original_base"] != member["implementation"]["base_head"]
                or page["prospective"] != [CHECKPOINT_FUTURE]):
            return False
        for field in ("head", "tree", "base", "integration_tip"):
            if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(page[field])):
                return False
        if (not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or _ancestor(ctx, page["base"], page["head"]) != "met"
                or ctx._git_out("rev-parse", page["head"] + "^{tree}") != page["tree"]
                or _checkpoint_rows(ctx, page["base"], page["head"]) != page["contribution"]):
            return False
        plan = _t027_blob(ctx, page["head"], T027_PLAN)
        rows = page["checkpoint_rows"]
        if (ck.plan_hash_text(plan) != T027_PLAN_HASH or not isinstance(rows, list) or not 0 < len(rows) <= 40
                or sum(row[0] not in CHECKPOINT_EXCEPTIONS for row in rows) > 35
                or rows != sorted(rows) or len({row[0] for row in rows}) != len(rows)
                or any(row not in page["contribution"] or not _checkpoint_eligible(ctx, row[0], plan) for row in rows)
                or any(row[0] != ".claude-plugin/plugin.json" or row not in page["contribution"] for row in page["remaining_uncovered"])):
            return False
        fields = {"at", "page_sha256", "round_nonce", "code", "rendered_at", "text", "allow_short_reply", "authorization_context"}
        if not isinstance(accepted, dict) or set(accepted) != fields or type(accepted["allow_short_reply"]) is not bool or ck._parse_time(accepted["at"]) is None:
            return False
        key = ck._secret(create=False)
        capture = accepted["authorization_context"]
        if (key is None or accepted["page_sha256"] != _amendment_digest(page)
                or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])
                or not approval_binding.capture_context_valid(capture, page["owner_session"], approval_binding.digest(accepted["text"]))):
            return False
        if capture["origin"] == "codex-host-transcript":
            proof = capture["transcript_proof"]
            if (proof["page_sha256"] != accepted["page_sha256"] or proof["round_nonce"] != accepted["round_nonce"]
                    or proof["action"] != CHECKPOINT_ACTION or proof["rendered_at"] != accepted["rendered_at"]):
                return False
        allowed = {approval_page.plain_line(CHECKPOINT_ACTION, "v4.15", accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        return accepted["text"] in allowed and approval_binding.consumed_capture_valid(ck._runs_dir(), capture, accepted["rendered_at"])
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, approval_page.PageError):
        return False


def _checkpoint_effective(ck, ctx, record, member, base, head):
    if not record or CHECKPOINT_FIELD not in record or member.get("version") != T027_MEMBER:
        return {}, []
    if ck is None or not checkpoint_entry_valid(ck, ctx, record):
        raise MinorMalformed("checkpoint-receipt-invalid")
    page = record[CHECKPOINT_FIELD][-1]["page"]
    if member.get("version") != page["member"]:
        return {}, []
    resolved_head = ctx._git_out("rev-parse", "--verify", head + "^{commit}")
    if not resolved_head:
        raise ObservationUnavailable("checkpoint-head-unavailable")
    if head == "HEAD":
        if not v415_index_flags_visible(ctx):
            raise MinorMalformed("checkpoint-index-flags-hidden")
        if _ancestor(ctx, page["head"], resolved_head) != "met":
            raise MinorMalformed("checkpoint-head-history-changed")
        paths = [row[0] for row in page["checkpoint_rows"]]
        rc, dirty = ctx.run([ctx.git, "-C", str(ctx.root), "status", "--porcelain", "--untracked-files=all", "--", *paths])
        if rc or dirty:
            raise MinorMalformed("checkpoint-worktree-contribution-changed")
    else:
        # A squash has no source ancestry. Authenticate the publication source independently.
        pr = ck._gh_json(ctx, record["repo"], "pr", "view", member["source_branch"], "--json",
                         "state,headRefName,baseRefName,headRefOid,mergeCommit")
        if (not isinstance(pr, dict) or pr.get("state") != "MERGED"
                or pr.get("headRefName") != member["source_branch"] or pr.get("baseRefName") != member["target_branch"]
                or not isinstance(pr.get("mergeCommit"), dict) or pr["mergeCommit"].get("oid") != resolved_head
                or not isinstance(pr.get("headRefOid"), str)
                or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", pr["headRefOid"])
                or _ancestor(ctx, page["head"], pr["headRefOid"]) != "met"):
            raise ObservationUnavailable("checkpoint-publication-source-unverified")
    if _ancestor(ctx, page["integration_tip"], base) != "met" and base != page["base"]:
        raise MinorMalformed("checkpoint-integration-history-changed")
    if _coordinator_conflict(ck, ctx, record, member, [*(r[0] for r in page["checkpoint_rows"]), *page["prospective"]], base):
        raise MinorMalformed("checkpoint-active-conflict")
    actual = {r[0]: r for r in _checkpoint_rows(ctx, base, head)}
    matched = {}
    for row in page["checkpoint_rows"]:
        if actual.get(row[0]) != row:
            raise MinorMalformed("checkpoint-contribution-changed")
        matched[row[0]] = row
    return matched, page["prospective"]


def check_checkpoint_write(ck: ModuleType, ctx: RepoContext, previous: dict, record: dict) -> None:
    if CHECKPOINT_FIELD not in previous and CHECKPOINT_FIELD not in record:
        return
    old, new = previous.get(CHECKPOINT_FIELD, []), record.get(CHECKPOINT_FIELD, [])
    if (not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old
            or len(new) not in (len(old), len(old) + 1) or not checkpoint_entry_valid(ck, ctx, record)):
        raise ck.MinorConflict("checkpoint-history-changed")
    if len(old) == len(new):
        return
    lease = ck._MINOR_LEASE.get()
    entry = new[-1]
    if (not lease or lease.get("checkpoint_append") != _amendment_digest(entry)
            or entry["page"]["record_sha256"] != lease["expected"]):
        raise ck.MinorConflict("checkpoint-append-not-captured")
    path = record_file(ck, ctx, str(record["minor"]))
    raw = path.read_bytes()
    snapshot = ck.MinorSnapshot(previous, path, raw, ctx)
    page = entry["page"]
    if checkpoint_page(ck, ctx, str(record["minor"]), snapshot, page["member"], page["head"],
                       {"write_paths": page["prospective"]}) != page:
        raise ck.MinorConflict("checkpoint-prewrite-state-changed")
    before, after = json.loads(approval_binding.canonical(previous)), json.loads(approval_binding.canonical(record))
    a, b = before.get("approvals", {}), after.get("approvals", {})
    left, right = a.get("transcript_decisions", []), b.get("transcript_decisions", [])
    if left != right:
        approval_binding.check_continuation_write(ck._runs_dir(), previous, record)
        accepted = entry["accepted"]
        if (len(right) != len(left) + 1 or right[:-1] != left or right[-1]["capture"] != accepted["authorization_context"]
                or right[-1]["action"] != CHECKPOINT_ACTION or right[-1]["page"] != entry["page"]
                or right[-1]["round_nonce"] != accepted["round_nonce"] or right[-1]["rendered_at"] != accepted["rendered_at"]):
            raise ck.MinorConflict("checkpoint-transport-changed")
        if "transcript_decisions" in a:
            b["transcript_decisions"] = left
        else:
            b.pop("transcript_decisions", None)
    if CHECKPOINT_FIELD in previous:
        after[CHECKPOINT_FIELD] = old
    else:
        after.pop(CHECKPOINT_FIELD, None)
    for value in (before, after):
        value.pop("approvals_hmac", None)
    if before != after:
        raise ck.MinorConflict("checkpoint-original-state-changed")


@minor_writer
def cmd_reconcile_checkpoint(ck: ModuleType, args: argparse.Namespace) -> int:
    ctx = repo_context(ck, args)
    record = _record_for_add_class(ck, ctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, ctx, args.minor, args, record, "reconcile-member-checkpoint")
    if routed is not None:
        return routed
    scope = _member_paths_input(ck, args.checkpoint_scope)
    page = checkpoint_page(ck, ctx, args.minor, record, args.member, args.head, scope)
    consumed = _consume(ck, ctx, args.minor, CHECKPOINT_ACTION, page, args.session, record["session_id"], text=args.text)
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if checkpoint_page(ck, ctx, args.minor, record, args.member, args.head, scope) != page:
        return ck._refused("page-changed")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": _amendment_digest(page),
        "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
        "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
        "authorization_context": pending.get("capture")}}
    record.setdefault(CHECKPOINT_FIELD, []).append(entry)
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    lease = ck._MINOR_LEASE.get()
    lease["checkpoint_append"] = _amendment_digest(entry)
    try:
        ck._write_record(record.record_path, record)
    finally:
        lease.pop("checkpoint_append", None)
    print(f"RECONCILED {T027_MEMBER} checkpoint (current adoption; original claims unchanged)")
    return 0


def _exact_execution_owner_result(ck: ModuleType, record: dict, page: dict, round_nonce: str | None = None) -> dict | None:
    """A verified historical result or exact current authority can satisfy a request."""
    history = execution_permission_history(ck, record, capture=True)
    if round_nonce is not None:
        for entry in history:
            if (entry['accepted']['round_nonce'] == round_nonce
                    and approval_binding.canonical(entry['page']) == approval_binding.canonical(page)):
                return entry
    for entry in reversed(history):
        if entry['page']['member'] == page.get('member'):
            return entry if approval_binding.canonical(entry['page']) == approval_binding.canonical(page) else None
    return None


def continuation_owner_results(ck: ModuleType, record: dict, issued: list[dict]) -> list[dict]:
    """Project exact persisted owner results; consumption alone is not success.

    The controller verifies the operational record before calling this reader.
    Recheck its signature here so report overlays cannot manufacture retirement.
    This reader never writes the record, authorizes work or consumes a capture.
    """
    key = ck._secret(create=False)
    if (key is None or record.get('schema') != 2
            or not hmac.compare_digest(str(record.get('approvals_hmac', '')), _sign(ck, record, key))):
        return []
    results = []
    for pending in issued:
        page = pending.get('page', {})
        same_owner = pending.get('session') == record.get('session_id')
        ancestral_result = not same_owner and pending.get('action') in {'add-class', _EXECUTION_ACTION, 'resume', AUTHORITY_BRIDGE_ACTION} and approval_binding.continuation_ancestor_valid(
            ck._runs_dir(), record, pending.get('session'), record.get('session_id'))
        if (not (same_owner or ancestral_result) or page.get('record_nonce') != record.get('nonce')
                or page.get('scope', {}).get('minor', record.get('minor')) != record.get('minor')):
            continue
        evidence = None
        if pending.get('action') == 'add-class':
            for entry in record.get('approvals', {}).get('classes', []):
                added = entry.get('added') or {}
                if (entry.get('class') == page.get('class')
                        and added.get('page_sha256') == hashlib.sha256(approval_binding.canonical(page)).hexdigest()
                        and approval_binding.consumed_capture_valid(ck._runs_dir(), added.get('authorization_context'), pending['rendered_at'])):
                    evidence = entry
                    break
        elif pending.get('action') == _EXECUTION_ACTION:
            evidence = _exact_execution_owner_result(ck, record, page, pending['nonce'])
        elif pending.get('action') == AUTHORITY_BRIDGE_ACTION:
            ctx = getattr(record, "context", None) or ck.RepoContext(Path((record.get("implementation_controller") or {}).get("repo_root") or record["repo_root"]), ck.Budget(20))
            evidence = next((entry for entry in authority_bridge_history(ck, ctx, record)
                if entry["page"] == page and entry["accepted"]["round_nonce"] == pending["nonce"]), None)
        elif pending.get('action') == 'resume' and approval_binding.continuation_ancestor_valid(
                ck._runs_dir(), record, pending.get('session'), record.get('session_id')):
            evidence = next((entry for entry in record.get('continuations', [])
                if entry['to_session'] == pending.get('session') and entry['round_nonce'] == pending['nonce']
                and approval_binding.canonical(entry['page']) == approval_binding.canonical(page)
                and approval_binding.consumed_capture_valid(ck._runs_dir(), entry['capture'], pending['rendered_at'])), None)
        if evidence is not None:
            results.append({'request_id': 'native:' + pending['issuance']['key'] + ':' + pending['nonce'],
                'verified': True, 'evidence': 'The signed native owner result matches the issued scope and genuine consumed capture.',
                'authority_receipt': hashlib.sha256(approval_binding.canonical(evidence)).hexdigest()})
    return results

def add_class_page(ck: ModuleType, token: str, record: dict, name: str | None) -> dict:
    """The canonical page that adds one class to a running minor record."""
    if name not in ADDABLE_CLASSES:
        raise ck.Malformed("--class must be one of " + ", ".join(ADDABLE_CLASSES))
    present = _classes(record)
    if name in present:
        raise ck.Malformed(f"the minor record already carries {name}")
    if "archive-minor" not in present:
        raise ck.Malformed(f"{name} is valid only with archive-minor, which this record does not carry")
    page = action_page(token, "add-class", str(record.get("nonce", "")))
    page["class"] = name
    return page


def _record_for_add_class(ck: ModuleType, rctx: RepoContext, token: str, session: str) -> dict | int:
    """The verified, live record a class is added to; completed, paused, blocked, or tampered refuses."""
    state = load_minor(ck, rctx, token, None if session == "auto" else session, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.forced is not None:
        print(state.forced[0])
        return state.forced[1]
    if state.record is None:
        for notice in state.notices:
            print(f"notice: {notice}", file=sys.stderr)
        print("no live minor run record for this scope and session", file=sys.stderr)
        return ck.EXIT_MALFORMED
    return state.record


def amendment_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict, filename: str | None) -> dict:
    """Validate the complete bounded amendment against the current integrated repository."""
    try:
        value = json.loads(Path(filename).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        raise ck.Malformed("amend-minor needs a readable --amendment JSON file") from None
    if not isinstance(value, dict) or set(value) - {"members", "gap_migration"} or not isinstance(value.get("members"), list) or not value["members"]:
        raise ck.Malformed("amendment needs a non-empty members list and optional gap_migration")
    existing = effective_members(ck, record)
    if ck.lock_live(record.record_path):
        raise ck.MinorConflict("runner-live")
    known = {m["version"] for m in existing}
    branches = {m["source_branch"] for m in existing}
    tags = {m["tag"] for m in existing}
    plans = scan_plans(rctx.root, *parse_minor(ck, token))
    target = _target(record)
    head = rctx._git_out("rev-parse", "HEAD")
    integration = rctx._git_out("rev-parse", "refs/remotes/origin/" + target)
    if not head or head != integration or _ls_remote_tip(rctx, target) != head:
        raise ck.Malformed("amendment requires the verified integration head")
    status_rc, status_out = rctx.run([rctx.git, "-C", str(rctx.root), "status", "--porcelain"])
    if status_rc or status_out.strip():
        raise ck.Malformed("amendment requires a clean controller worktree")
    approved_push = (record.get("approvals") or {}).get("push_remote_url")
    if (rctx.push_remote_url != approved_push or str(rctx.url_repo(rctx.push_remote_url)).lower() != str(record["repo"]).lower()
            or ck.repo_host.verify_push_route(rctx.root, rctx.push_remote_url, git=rctx.git, run=rctx.run, branch=target)[0] != "met"):
        raise ck.Malformed("amendment push route outside original approval")
    forbidden = {"spend", "unattended-with-bypass", "gap-migration", "archive-minor", "minor-close-pr", "defer-gaps", "carry-gaps"}
    heads = _feat_heads(ck, rctx)
    for member in value["members"]:
        if not isinstance(member, dict) or set(member) != _AMENDMENT_DESCRIPTOR_FIELDS:
            raise ck.Malformed("amendment member must give its exact descriptor and approvals")
        version = member["version"]
        if (not isinstance(version, str) or not PLAN_TOKEN_RE.fullmatch(version)
                or minor_of(version) != parse_minor(ck, token) or version in known
                or version_order(version) <= max(version_order(m["version"]) for m in existing)):
            raise ck.Malformed("amendment member is duplicate or precedes frozen release order")
        found = [p for p in plans if p.version == version]
        if (len(found) != 1 or found[0].rel != member["plan_path"]
                or ck.plan_hash_text(found[0].text) != member["plan_sha256"]):
            raise ck.Malformed("amendment plan identity changed or ambiguous")
        if found[0].status in DONE_STATUSES or shipped(ck, rctx, str(record["repo"]), version) != "unmet":
            raise ck.Malformed("amendment plan is already closed or its release cannot be verified")
        rc, integrated = rctx.run([rctx.git, "-C", str(rctx.root), "show", f"{head}:{member['plan_path']}"])
        if rc or ck.plan_hash_text(integrated) != member["plan_sha256"]:
            raise ck.Malformed("amendment plan is not integrated")
        if (member["target_branch"] != target or member["release_version"] != version
                or not all(isinstance(member[k], str) and BRANCH_RE.fullmatch(member[k]) for k in ("source_branch", "target_branch", "tag"))
                or member["source_branch"] in branches or member["tag"] in tags):
            raise ck.Malformed("amendment branch or release identity invalid")
        owner = ownership(ck, rctx, found[0], heads, integration,
                          {m["source_branch"] for m in existing}, record_file(ck, rctx, token))
        if owner:
            raise ck.Malformed("amendment member owned by another run")
        if ck.repo_host.verify_push_route(rctx.root, rctx.push_remote_url, git=rctx.git, run=rctx.run,
                                         branch=member["source_branch"])[0] != "met":
            raise ck.Malformed("amendment member push route outside original approval")
        approval = member["approvals"]
        if (not isinstance(approval, dict) or set(approval) != {"classes", "cleanup"}
                or not isinstance(approval["classes"], list) or not isinstance(approval["cleanup"], dict)
                or set(approval["cleanup"]) != {"branches", "worktrees"}):
            raise ck.Malformed("amendment member approvals invalid")
        seen = set()
        for grant in approval["classes"]:
            if (not isinstance(grant, dict) or set(grant) - {"class", "bound"}
                    or not isinstance(grant.get("class"), str) or grant["class"] in seen
                    or grant["class"] in forbidden or grant["class"] not in ck.APPROVAL_CLASSES):
                raise ck.Malformed("amendment class must be an explicit supported member grant")
            seen.add(grant["class"])
            if grant["class"] == "release" and grant.get("bound") != version:
                raise ck.Malformed("amendment release grant must bind the member version")
        for name, paths in approval["cleanup"].items():
            if not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths):
                raise ck.Malformed("amendment cleanup must list exact paths")
            if name == "branches" and any(p != member["source_branch"] for p in paths):
                raise ck.Malformed("amendment cleanup branch outside member scope")
            if name == "worktrees" and paths:
                raise ck.Malformed("amendment cannot authorize pre-existing worktree deletion")
            if paths and "cleanup-merged" not in seen:
                raise ck.Malformed("amendment cleanup needs an explicit cleanup-merged grant")
        known.add(version)
        branches.add(member["source_branch"])
        tags.add(member["tag"])
    if [m["version"] for m in value["members"]] != sorted((m["version"] for m in value["members"]), key=version_order):
        raise ck.Malformed("amendment members must follow release order")
    gaps = value.get("gap_migration", {"items": [], "named_high_risk_ids": []})
    if (not isinstance(gaps, dict) or set(gaps) != {"items", "named_high_risk_ids"}
            or not isinstance(gaps["items"], list) or not isinstance(gaps["named_high_risk_ids"], list)):
        raise ck.Malformed("amendment gap_migration invalid")
    ids = []
    old_ids, _old_named = migration_class(record)
    ledgers, unreadable = load_ledgers(rctx.root)
    if unreadable:
        raise ck.Malformed("amendment gap ledgers unreadable")
    for item in gaps["items"]:
        if (not isinstance(item, dict) or set(item) != {"id", "reason"}
                or not isinstance(item["id"], str) or normalize_gap_id(item["id"]) != item["id"]
                or item["reason"] not in MIGRATION_REASONS or item["id"] in ids or item["id"] in old_ids
                or item["id"].split("#")[0] != token):
            raise ck.Malformed("amendment gap must name an exact id and allowed migration reason")
        held = [gap for ledger in ledgers if ledger.token() == item["id"].split("#")[0]
                for gap in ledger.items if gap.gid == item["id"].split("#")[1] and gap.state == "open"]
        if len(held) != 1 or (held[0].sensitive() and item["id"] not in gaps["named_high_risk_ids"]):
            raise ck.Malformed("amendment gap must be unique, open and explicitly named when high risk")
        ids.append(item["id"])
    if (not all(isinstance(i, str) and i in ids for i in gaps["named_high_risk_ids"])
            or len(set(gaps["named_high_risk_ids"])) != len(gaps["named_high_risk_ids"])):
        raise ck.Malformed("amendment named gaps must be unique explicit grant ids")
    history = record.get("minor_amendments", [])
    return {"action": "amend-minor", "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"], "owner_session": record["session_id"],
            "record_sha256": record.loaded_sha256, "original_members_sha256": _amendment_digest(record["members"]),
            "controller": controller_identity(ck, rctx, record, record.record_path),
            "push_remote_url": approved_push, "integration_head": head, "sequence": len(history) + 1,
            "previous_history_sha256": _amendment_digest(history), "members": value["members"],
            "gap_migration": gaps, "spend_caps": (record.get("approvals") or {}).get("spend_caps") or {}}


@minor_writer
def cmd_record_amend_minor(ck: ModuleType, args: argparse.Namespace) -> int:
    """Append exactly the fresh captured native scope, preserving all original operational state."""
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, rctx, args.minor, args, record, "amend-minor")
    if routed is not None:
        return routed
    page = amendment_page(ck, rctx, args.minor, record, args.amendment)
    # Verify before spending. The approval code is single-use, and this recheck used to run only
    # after it was spent, so a recheck that ran out of budget burned the approval and wrote
    # nothing. Each expensive stage gets its own budget, as the controller handoff does.
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    if amendment_page(ck, rctx, args.minor, record, args.amendment) != page:
        return ck._refused("page-changed")
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    consumed = _consume(ck, rctx, args.minor, "amend-minor", page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    if amendment_page(ck, rctx, args.minor, record, args.amendment) != page:
        return ck._refused("page-changed")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": _amendment_digest(page),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    record["minor_amendment_format"] = MINOR_AMENDMENT_PROTOCOL
    record.setdefault("minor_amendments", []).append(entry)
    record.setdefault("minor_amendment_members", []).extend(json.loads(json.dumps(page["members"])))
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["minor_amendment_append"] = {"entry_sha256": _amendment_digest(entry), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record.record_path, record)
    finally:
        active.pop("minor_amendment_append", None)
    print(f"AMENDED minor {args.minor} members={len(page['members'])}")
    return 0


@minor_writer
def cmd_record_add_class(ck: ModuleType, args: argparse.Namespace) -> int:
    """Add one ADDABLE_CLASSES class to a running minor record from the user's genuine paste.

    The same round as answer, pause and resume: `record render --action add-class`
    shows the page, the user pastes its line in the record's own session, and this
    consumes that captured prompt once. Only the named class is added, with its
    provenance, and the record is re-signed; nothing else in the record changes.
    """
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    record = _record_for_add_class(ck, rctx, token, args.session)
    if isinstance(record, int):
        return record
    name = args.added_class
    if name in ADDABLE_CLASSES and name in _classes(record):
        _finish_owner_recovery(ck, rctx, token, record['session_id'], 'add-class', name=name)
        print(f"ALREADY ADDED {name} minor {token}")
        return 0
    page = add_class_page(ck, token, record, name)

    def apply(rec: dict, decision: dict, mode: object, at: str) -> str:
        approval_binding.record_mode_authorization(rec, 'add-class', decision, mode, at=at, **{'class': name})
        rec['approvals']['classes'].append({
            'class': name, 'text': f'Added by the {decision.mode} approval mode; no captured answer.',
            'added': {'at': at, 'page_sha256': hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
                      'origin': 'mode-authorized', 'mode': decision.mode}})
        return f'ADDED {name} minor {token}'

    routed = _mode_route_minor(ck, rctx, token, args, record, 'add-class', apply)
    if routed is not None:
        return routed
    consumed = _consume(ck, rctx, token, "add-class", page, args.session, str(record.get("session_id") or ""), text=args.text,
                        recovery_record=record)
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) not in {
        approval_binding.normalize(x) for x in [*pending["paste_lines"], approval_binding.pasted(pending)]
    }:
        return ck._refused("approval-not-captured")
    record["approvals"]["classes"].append({
        "class": name,
        "text": approval_binding.pasted(pending),
        "added": {
            "at": ck._now(),
            "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
            "authorization_context": pending.get("capture"),
        },
    })
    # `approvals` is signed, so the added class is a signed update, never an unsigned edit.
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    ck._write_record(record_file(ck, rctx, token), record)
    _finish_owner_recovery(ck, rctx, token, record['session_id'], 'add-class', name=name)
    print(f"ADDED {name} minor {token}")
    return 0


# This is one reviewed historical repair, not a configurable exception registry.
REVIEWED_HISTORICAL_SCOPE = {
    "repo": "bendourthe/Nexus-Hub",
    "minor": "v4.14",
    "member": "v4.14.2",
    "merge": "d2d7bff7a0c192437eddcbdb677880791ea3f501",
    "first_parent": "e90dbacc75491b1c57445b4bf68a5620b4188557",
    "second_parent": "944d07f40eeebc8d52204684a3cab907f331806d",
    "tree": "de7ccaeea43d697f25552f6330ac261af1d867b0",
    "rows": (
        ("MANIFEST.sha256", "100644", "100644", "bca95a092cc4b649e6999a86b3badebf5ef86674", "aeadf59f67ea686f30a18407f65bc895c646dbae", "M"),
        ("scripts/check_installer_smoke.py", "100644", "100644", "b2d3c6ab5f76f970ca6989bacc084f114105f505", "bc9732e3b2d032f25f26bac623b39ea46e57c29d", "M"),
        ("scripts/ci/verify_scenarios.py", "100644", "100644", "31fd6838cbc890339eded7bae7a2d40fd2ef2354", "1d11d5a948f965a9544bc9b08d6eec1fb97510fa", "M"),
        ("tests/ci/test_ci_scenarios.py", "100644", "100644", "6b03873afac9f70dfeef6224d00d77af6a298560", "aff21219be765f15ac3e3e506c2bfe8932dae1d0", "M"),
        ("tests/installer/test_installer_smoke_postconditions.py", "100644", "100644", "16cce5814f60aa9264cf48685582ad134c364b99", "31c4bbc266465431ae6cdd9d9d3dcda366414f00", "M"),
        ("tests/skills/test_installer_parity_lifecycle.py", "100644", "100644", "63aed6212aadd3116ae5e4d7aae8c04fceade272", "1b10a0d084ca08c874a5d4517a8c09d2009dcebc", "M")
    )
}


def _historical_claims_sha256(member: dict) -> str:
    frozen = {"implementation": member.get("implementation"),
              "coordinator_paths": member.get("coordinator_paths", []), "start_head": member.get("start_head")}
    return hashlib.sha256(approval_binding.canonical(frozen)).hexdigest()


def _is_reviewed_v414_scope(record: dict, member: dict, merge: object) -> bool:
    expected = REVIEWED_HISTORICAL_SCOPE
    return (record.get("repo") == expected["repo"] and record.get("minor") == expected["minor"]
            and member.get("version") == expected["member"] and merge == expected["merge"])


def historical_scope_bounds(rctx: RepoContext, record: dict, member: dict, merge: str,
                            ck: ModuleType | None = None) -> dict:
    """The reviewed v4.14.2 descriptor keeps its fixed rows; any other merge derives its own."""
    if _is_reviewed_v414_scope(record, member, merge):
        return _reviewed_v414_bounds(rctx, record, member, merge)
    bounds = merged_scope_gap(ck, rctx, record, member, merge)
    if bounds["blocked"]:
        raise MinorMalformed("merged-scope-protected-path")
    bounds.pop("blocked")
    return bounds


def merged_scope_gap(ck: ModuleType | None, rctx: RepoContext, record: dict, member: dict, merge: str) -> dict:
    """Derive, never accept, the literal files one merged member changed outside its recorded claims.

    The list is `git diff` of the merge against its integration parent, minus every path the
    historical claim audit already treats as claimed. Unclaimed files that the coordinator owns
    are returned apart as `coordinator_rows`, so a reader sees what the member did versus what
    the coordinator added. Files the audit will never accept come back as `blocked`.
    """
    if not isinstance(merge, str) or not re.fullmatch(r"[0-9a-f]{40}", merge):
        raise MinorMalformed("merged-scope-invalid-merge")
    implementation = member.get("implementation")
    if not isinstance(implementation, dict):
        raise MinorMalformed("historical-scope-original-claims-missing")
    writes = implementation.get("write_paths")
    coordinator = member.get("coordinator_paths", [])
    if (not isinstance(writes, list) or not isinstance(coordinator, list)
            or any(not isinstance(p, str) for p in [*writes, *coordinator])):
        raise MinorMalformed("historical-scope-original-claims-invalid")
    start = member.get("start_head") or implementation.get("base_head")
    parents = rctx._git_out("rev-list", "--parents", "-n", "1", merge).split()
    if len(parents) != 3 or parents[0] != merge:
        raise MinorMalformed("merged-scope-not-a-merge-commit")
    if not isinstance(start, str) or any(_ancestor(rctx, start, p) != "met" for p in parents[1:]):
        raise MinorMalformed("historical-scope-base-unverified")
    tree = rctx._git_out("rev-parse", "--verify", merge + "^{tree}")
    rc, raw = rctx.run([rctx.git, "-C", str(rctx.root), "diff", "--raw", "--no-abbrev", "--no-renames", "-z",
                        parents[1], merge, "--"])
    pieces = raw.split("\0") if not rc else []
    if rc or not pieces or pieces[-1] != "" or len(pieces) % 2 != 1:
        raise ObservationUnavailable("historical-scope-diff-unavailable")
    archived = _archive_only_paths(rctx, record, member, parents[1], merge)
    if archived is None:
        raise ObservationUnavailable("historical-scope-diff-unavailable")
    checkpoints, prospective = _checkpoint_effective(ck, rctx, record, member, parents[1], merge)
    claims = [*writes, *(coordinator if member.get("start_head") else []),
              *_permitted_implementation_writes(ck, record, member), *prospective]
    reserved = _coordinator_paths(rctx, str(record["minor"]), [])
    rows: list = []
    owned: list = []
    blocked: list = []
    seen: set[str] = set()
    for index in range(0, len(pieces) - 1, 2):
        metadata, path = pieces[index:index + 2]
        fields = metadata.removeprefix(":").split()
        if (not metadata.startswith(":") or len(fields) != 5 or fields[4] not in {"A", "M", "D"}
                or path.casefold() in seen):
            raise MinorMalformed("historical-scope-diff-invalid")
        seen.add(path.casefold())
        if path in archived or path in checkpoints:
            continue
        _literal_path(rctx.root, path + "/" if (rctx.root / path).is_dir() else path)
        permitted = _member_write_permitted(ck, record, member, path)
        if _sensitive_write(rctx, path, []) and not permitted:
            blocked.append([path, "sensitive"])
        elif fields[0] not in {"000000", "100644", "100755"} or fields[1] not in {"000000", "100644", "100755"}:
            blocked.append([path, "not-a-regular-file"])
        elif path == _EXECUTION_REGISTRY and not _execution_registration_audit(ck, rctx, record, member, parents[1], merge):
            blocked.append([path, "execution-registry"])
        elif any(_overlap(path, claim) for claim in claims):
            continue
        elif _coordinator_name(path) or any(_overlap(path, q) for q in reserved):
            owned.append((path, *fields[:4], fields[4]))
        else:
            rows.append((path, *fields[:4], fields[4]))
    return {"merge": merge, "first_parent": parents[1], "second_parent": parents[2], "tree": tree,
            "rows": [list(r) for r in sorted(rows)], "coordinator_rows": [list(r) for r in sorted(owned)],
            "blocked": sorted(blocked)}


def _reviewed_v414_bounds(rctx: RepoContext, record: dict, member: dict, merge: str) -> dict:
    """Recompute the complete uncovered contribution for the single reviewed merge."""
    expected = REVIEWED_HISTORICAL_SCOPE
    if (record.get("repo") != expected["repo"] or record.get("minor") != expected["minor"]
            or member.get("version") != expected["member"] or merge != expected["merge"]):
        raise MinorMalformed("historical-scope-outside-reviewed-repair")
    parents = rctx._git_out("rev-list", "--parents", "-n", "1", merge).split()
    if parents != [merge, expected["first_parent"], expected["second_parent"]]:
        raise MinorMalformed("historical-scope-merge-changed")
    tree = rctx._git_out("rev-parse", "--verify", merge + "^{tree}")
    if tree != expected["tree"]:
        raise MinorMalformed("historical-scope-tree-changed")
    implementation = member.get("implementation")
    if not isinstance(implementation, dict):
        raise MinorMalformed("historical-scope-original-claims-missing")
    writes = implementation.get("write_paths")
    coordinator = member.get("coordinator_paths", [])
    if (not isinstance(writes, list) or not isinstance(coordinator, list)
            or any(not isinstance(p, str) for p in [*writes, *coordinator])):
        raise MinorMalformed("historical-scope-original-claims-invalid")
    start = member.get("start_head") or implementation.get("base_head")
    if not isinstance(start, str) or any(_ancestor(rctx, start, p) != "met" for p in parents[1:]):
        raise MinorMalformed("historical-scope-base-unverified")
    rc, raw = rctx.run([rctx.git, "-C", str(rctx.root), "diff", "--raw", "--no-abbrev", "--no-renames", "-z",
                        expected["first_parent"], merge, "--"])
    if rc:
        raise ObservationUnavailable("historical-scope-diff-unavailable")
    pieces = raw.split("\0")
    if not pieces or pieces[-1] != "" or len(pieces) % 2 != 1:
        raise MinorMalformed("historical-scope-diff-invalid")
    rows = []
    seen: set[str] = set()
    claims = [*writes, *(coordinator if member.get("start_head") else [])]
    for index in range(0, len(pieces) - 1, 2):
        metadata, path = pieces[index:index + 2]
        fields = metadata.removeprefix(":").split()
        if (not metadata.startswith(":") or len(fields) != 5 or fields[4] not in {"A", "M", "D"}
                or path.casefold() in seen):
            raise MinorMalformed("historical-scope-diff-invalid")
        seen.add(path.casefold())
        if any(_overlap(path, claim) for claim in claims):
            continue
        _literal_path(rctx.root, path)
        if (path.endswith("/") or (rctx.root / path).is_dir()
                or _sensitive_write(rctx, path, []) or _coordinator_name(path)
                or any(_overlap(path, p) for p in _coordinator_paths(rctx, str(record["minor"]), []))):
            raise MinorMalformed("historical-scope-protected-path")
        if fields[0] not in {"000000", "100644", "100755"} or fields[1] not in {"000000", "100644", "100755"}:
            raise MinorMalformed("historical-scope-nonregular-path")
        rows.append((path, *fields[:4], fields[4]))
    if sorted(rows) != sorted(expected["rows"]):
        raise MinorMalformed("historical-scope-uncovered-set-changed")
    return {"merge": merge, "first_parent": parents[1], "second_parent": parents[2], "tree": tree,
            "rows": [list(row) for row in sorted(rows)]}


def supplement_scope_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                          version: str | None, merge: str | None) -> dict:
    """Bind the render and consume round to one current, authenticated generation."""
    member = next((m for m in ordered_members(record) if m.get("version") == version), None)
    if member is None or token != record.get("minor"):
        raise ck.Malformed("historical-scope-outside-reviewed-repair")
    if not isinstance(merge, str) or not re.fullmatch(r"[0-9a-f]{40}", merge):
        raise ck.Malformed("merged-scope-invalid-merge")
    if member.get("historical_scope_supplements"):
        raise ck.Malformed("historical-scope-already-supplemented")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    raw = record.record_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    status, actual_merge = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
    if status != "merged" or actual_merge != merge:
        raise ck.Malformed("historical-scope-publication-unverified")
    try:
        bounds = historical_scope_bounds(rctx, record, member, merge, ck)
    except MinorMalformed as exc:
        raise ck.Malformed(str(exc)) from None
    if not bounds["rows"] and not bounds.get("coordinator_rows"):
        raise ck.Malformed("merged-scope-nothing-to-supplement")
    controller = record.get("implementation_controller") or {"repo_root": record.get("repo_root")}
    return {"action": "supplement-scope", "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"], "controller": controller,
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": member["version"], "plan_sha256": member["plan_sha256"],
            "claims_sha256": _historical_claims_sha256(member), "merge_bounds": bounds}


def _historical_plan_hash_valid(
    ck: ModuleType, rctx: RepoContext, record: dict, member: dict, frozen: str,
) -> bool:
    """Retain a captured plan identity only through the native archive's original Git witness."""
    if frozen == member.get("plan_sha256"):
        return True
    archived = member.get("archived")
    if not isinstance(archived, dict) or frozen != archived.get("original_sha256"):
        return False
    plans = [plan for plan in scan_plans(rctx.root, *parse_minor(ck, str(record["minor"])))
             if plan.version == member.get("version")]
    if len(plans) != 1:
        return False
    original = _signed_original_plan(rctx, record, member, plans[0], ck)
    return original is not None and ck.plan_hash_text(original.text) == frozen


def _historical_scope_entry_valid(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                                  merge: str, entry: object, *, verify_capture: bool = False) -> bool:
    """Validate signed historical provenance without rebinding it to a later session."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        page_fields = {"action", "scope", "record_nonce", "repo", "controller", "owner_session", "record_sha256",
                       "member", "plan_sha256", "claims_sha256", "merge_bounds"}
        accepted_fields = {"at", "page_sha256", "round_nonce", "code", "rendered_at", "text",
                           "allow_short_reply", "authorization_context"}
        if (not isinstance(page, dict) or set(page) != page_fields or not isinstance(accepted, dict)
                or set(accepted) != accepted_fields):
            return False
        if (page["action"] != "supplement-scope" or page["scope"] != {"kind": "minor", "minor": record["minor"]}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or page["member"] != member["version"]
                or not _historical_plan_hash_valid(ck, rctx, record, member, page["plan_sha256"])
                or page["claims_sha256"] != _historical_claims_sha256(member)
                or approval_binding.canonical(page["merge_bounds"])
                   != approval_binding.canonical(historical_scope_bounds(rctx, record, member, merge, ck))):
            return False
        if (not isinstance(page["owner_session"], str) or not page["owner_session"]
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
                or not isinstance(accepted["at"], str) or not accepted["at"]
                or type(accepted["allow_short_reply"]) is not bool
                or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))):
            return False
        controller = page["controller"]
        legacy = {"repo_root", "git_common_dir"}
        transferred = legacy | {"origin_root", "origin_record_key", "generation", "previous_root", "head", "at"}
        if set(controller) not in ({"repo_root"}, legacy, transferred):
            return False
        if not isinstance(controller["repo_root"], str) or not Path(controller["repo_root"]).is_absolute():
            return False
        if "git_common_dir" in controller and (not isinstance(controller["git_common_dir"], str)
                                                or not Path(controller["git_common_dir"]).is_absolute()):
            return False
        if set(controller) == transferred and (type(controller["generation"]) is not int or controller["generation"] < 1
                or not all(isinstance(controller[k], str) and controller[k] for k in transferred - {"generation"})
                or not re.fullmatch(r"[0-9a-f]{40}", controller["head"])
                or not re.fullmatch(r"[0-9a-f]{64}", controller["origin_record_key"])):
            return False
        key = ck._secret(create=False)
        if key is None or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"]):
            return False
        if accepted["page_sha256"] != hashlib.sha256(approval_binding.canonical(page)).hexdigest():
            return False
        context = accepted["authorization_context"]
        if (not isinstance(accepted["text"], str) or not accepted["text"]
                or not isinstance(context, dict) or context.get("session_id") != page["owner_session"]
                or context.get("prompt_sha256") != approval_binding.digest(accepted["text"])):
            return False
        allowed = {approval_page.plain_line("supplement-scope", str(record["minor"]), accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        if (not approval_binding.capture_context_valid(context)
                                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        return (accepted["text"] in allowed and (not verify_capture
                or approval_binding.consumed_capture_valid(ck._runs_dir(), context, accepted["rendered_at"])))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ObservationUnavailable, approval_page.PageError):
        return False


def _historical_scope_paths(ck: ModuleType | None, rctx: RepoContext, record: dict | None,
                            member: dict, merge: str) -> set[str] | None:
    entries = member.get("historical_scope_supplements", [])
    if entries == []:
        return set()
    if (ck is None or not isinstance(record, dict) or not isinstance(entries, list) or len(entries) != 1
            or approval_binding.canonical(next((m for m in _member_list(record)
                                                if m.get("version") == member.get("version")), None))
               != approval_binding.canonical(member)):
        return None
    key = ck._secret(create=False)
    if (key is None or not hmac.compare_digest(str(record.get("approvals_hmac", "")), _sign(ck, record, key))
            or not _historical_scope_entry_valid(ck, rctx, record, member, merge, entries[0])):
        return None
    bounds = entries[0]["page"]["merge_bounds"]
    return {row[0] for row in [*bounds["rows"], *bounds.get("coordinator_rows", [])]}


def check_historical_scope_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every native writer preserves accepted entries, including a removed member."""
    before = [m for key in ("members", "minor_amendment_members") for m in previous.get(key, [])]
    after = [m for key in ("members", "minor_amendment_members") for m in record.get(key, [])]
    if not any(isinstance(m, dict) and "historical_scope_supplements" in m for m in [*before, *after]):
        return
    if (not all(isinstance(m, dict) for m in [*before, *after])
            or len({m.get("version") for m in before}) != len(before)
            or len({m.get("version") for m in after}) != len(after)):
        raise ck.MinorConflict("historical-scope-invalid-members")
    old = {m.get("version"): m for m in before}
    new = {m.get("version"): m for m in after}
    added = []
    for version in old.keys() | new.keys():
        left = old.get(version, {}).get("historical_scope_supplements", [])
        right = new.get(version, {}).get("historical_scope_supplements", [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) > 1
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left) or len(right) < len(left)):
            raise ck.MinorConflict("historical-scope-not-append-only")
        for entry in right[len(left):]:
            added.append((version, entry))
    if not added:
        return
    active = ck._MINOR_LEASE.get()
    if len(added) != 1 or not active:
        raise ck.MinorConflict("historical-scope-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
             "record_sha256": active["expected"]}
    if active.get("historical_scope_append") != grant:
        raise ck.MinorConflict("historical-scope-append-not-captured")
    def original(value: dict) -> dict:
        copied = json.loads(json.dumps(value))
        copied.pop("approvals_hmac", None)
        for item in _member_list(copied):
            item.pop("historical_scope_supplements", None)
        return copied
    if approval_binding.canonical(original(previous)) != approval_binding.canonical(original(record)):
        raise ck.MinorConflict("historical-scope-unrelated-record-change")
    if (entry.get("page", {}).get("record_sha256") != active["expected"]
            or not _historical_scope_entry_valid(ck, rctx, record, new[version],
                                                  entry["page"]["merge_bounds"]["merge"], entry, verify_capture=True)):
        raise ck.MinorConflict("historical-scope-invalid-entry")


@minor_writer
def cmd_record_supplement_scope(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision; append historical authority without changing claims."""
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, rctx, args.minor, args, record, "supplement-scope")
    if routed is not None:
        return routed
    page = supplement_scope_page(ck, rctx, args.minor, record, args.member, args.merge)
    consumed = _consume(ck, rctx, args.minor, "supplement-scope", page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    entry = {"page": page, "accepted": {"at": ck._now(),
             "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    member = next(m for m in ordered_members(record) if m["version"] == args.member)
    member.setdefault("historical_scope_supplements", []).append(entry)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["historical_scope_append"] = {"member": args.member,
                                          "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
                                          "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("historical_scope_append", None)
    print(f"SUPPLEMENTED historical scope {args.member}")
    return 0


def cmd_record_scope_gap(ck: ModuleType, args: argparse.Namespace) -> int:
    """Read-only preview of exactly what `supplement-scope` would ask the maintainer to approve."""
    rctx = repo_context(ck, args)
    state = load_minor(ck, rctx, args.minor, None, minor_protocol=MINOR_AMENDMENT_PROTOCOL,
                       execution_protocol=MINOR_EXECUTION_PROTOCOL)
    record = state.record
    if record is None:
        print("no live minor run record for this scope", file=sys.stderr)
        return ck.EXIT_MALFORMED
    member = next((m for m in ordered_members(record) if m.get("version") == args.member), None)
    if member is None:
        print("REFUSED merged-scope-unknown-member")
        return 1
    status, actual = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
    print(f"scope-gap minor {args.minor} member {args.member} merge {args.merge}")
    print(f"pull-request-merge {status} {actual or '-'}")
    try:
        if _is_reviewed_v414_scope(record, member, args.merge):
            print("reviewed-descriptor v4.14.2 (fixed rows; use supplement-scope as documented)")
        bounds = merged_scope_gap(ck, rctx, record, member, args.merge)
    except (MinorMalformed, ObservationUnavailable) as exc:
        print(f"REFUSED {exc}")
        return 1
    print(f"integration-parent {bounds['first_parent']}")
    print(f"tree {bounds['tree']}")
    print(f"claim-audit {_historical_claim_status(rctx, member, args.merge, record, ck)}")
    for title, key in (("member contribution", "rows"), ("coordinator contribution", "coordinator_rows")):
        print(f"{title} ({len(bounds[key])})")
        for path, mode_before, mode_after, blob_before, blob_after, kind in bounds[key]:
            print(f"  {kind} {path} {mode_before}:{blob_before} -> {mode_after}:{blob_after}")
    print(f"never supplementable ({len(bounds['blocked'])})")
    for path, reason in bounds["blocked"]:
        print(f"  {reason} {path}")
    problems = []
    if status != "merged" or actual != args.merge:
        problems.append("merge-is-not-the-recorded-pull-request-merge")
    if bounds["blocked"]:
        problems.append("merged-scope-protected-path")
    if not bounds["rows"] and not bounds["coordinator_rows"]:
        problems.append("merged-scope-nothing-to-supplement")
    if member.get("historical_scope_supplements"):
        problems.append("historical-scope-already-supplemented")
    print("VERDICT " + ("supplementable" if not problems else "refused: " + ", ".join(problems)))
    return 0 if not problems else 1

M5_MANIFEST_PERMISSION = {"repo": "bendourthe/Nexus-Hub", "minor": "v4.14", "member": "v4.14.5", "path": "MANIFEST.sha256"}


def _manifest_implementation_sha256(member: dict) -> str:
    return hashlib.sha256(approval_binding.canonical(member.get("implementation"))).hexdigest()


def _manifest_bounds(record: dict, member: dict) -> bool:
    expected = M5_MANIFEST_PERMISSION
    return (record.get("repo") == expected["repo"] and record.get("minor") == expected["minor"]
            and member.get("version") == expected["member"] and expected["path"] == "MANIFEST.sha256"
            and isinstance(member.get("implementation"), dict))


def _manifest_original_scope(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                             *, base: str | None = None) -> bool:
    if not _manifest_bounds(record, member) or member.get("start_head"):
        return False
    worker, status, _ = _worker_context(ck, rctx, record, member, rctx.budget, base=base, canonical_merged=False)
    return worker is not None and status == "met"


def manifest_permission_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                             version: str | None) -> dict:
    """Bind one future publication duty without changing admitted worker claims."""
    member = next((m for m in record["members"] if m.get("version") == version), None)
    if member is None or token != M5_MANIFEST_PERMISSION["minor"] or not _manifest_bounds(record, member):
        raise ck.Malformed("manifest-permission-outside-reviewed-member")
    if member.get("manifest_coordinator_permissions") or member.get("start_head"):
        raise ck.Malformed("manifest-permission-already-recorded-or-started")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    raw = record.record_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    status, _merge = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
    if status != "not-merged":
        raise ck.Malformed("manifest-permission-publication-unverified")
    if not _manifest_original_scope(ck, rctx, record, member):
        raise ck.Malformed("manifest-permission-original-scope-unverified")
    return {"action": "permit-manifest", "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": member["version"], "path": "MANIFEST.sha256", "plan_sha256": member["plan_sha256"],
            "implementation_sha256": _manifest_implementation_sha256(member),
            "source_branch": member["source_branch"], "target_branch": member["target_branch"]}


def _manifest_permission_valid(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                                  entry: object, *, verify_capture: bool = False) -> bool:
    """Validate the signed dormant permission after legitimate session and publication updates."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        page_fields = {"action", "scope", "record_nonce", "repo", "controller", "owner_session", "record_sha256",
                       "member", "path", "plan_sha256", "implementation_sha256", "source_branch", "target_branch"}
        mode_variant = isinstance(accepted, dict) and accepted.get("origin") == "mode-authorized"
        accepted_fields = approval_binding.MODE_ENTRY_FIELDS if mode_variant else {
            "at", "page_sha256", "round_nonce", "code", "rendered_at", "text",
            "allow_short_reply", "authorization_context"}
        if (not isinstance(page, dict) or set(page) != page_fields or not isinstance(accepted, dict)
                or set(accepted) != accepted_fields):
            return False
        if (page["action"] != "permit-manifest" or page["scope"] != {"kind": "minor", "minor": record["minor"]}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or page["member"] != member["version"] or page["plan_sha256"] != member["plan_sha256"]
                or not _manifest_bounds(record, member) or page["path"] != "MANIFEST.sha256"
                or page["implementation_sha256"] != _manifest_implementation_sha256(member)
                or page["source_branch"] != member["source_branch"] or page["target_branch"] != member["target_branch"]):
            return False
        if (not isinstance(page["owner_session"], str) or not page["owner_session"]
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
                or not isinstance(accepted["at"], str) or not accepted["at"]
                or (not mode_variant and (type(accepted["allow_short_reply"]) is not bool
                                          or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))))):
            return False
        controller = page["controller"]
        legacy = {"repo_root", "git_common_dir"}
        transferred = legacy | {"origin_root", "origin_record_key", "generation", "previous_root", "head", "at"}
        if set(controller) not in ({"repo_root"}, legacy, transferred):
            return False
        if not isinstance(controller["repo_root"], str) or not Path(controller["repo_root"]).is_absolute():
            return False
        if "git_common_dir" in controller and (not isinstance(controller["git_common_dir"], str)
                                                or not Path(controller["git_common_dir"]).is_absolute()):
            return False
        if set(controller) == transferred and (type(controller["generation"]) is not int or controller["generation"] < 1
                or not all(isinstance(controller[k], str) and controller[k] for k in transferred - {"generation"})
                or not re.fullmatch(r"[0-9a-f]{40}", controller["head"])
                or not re.fullmatch(r"[0-9a-f]{64}", controller["origin_record_key"])):
            return False
        key = ck._secret(create=False)
        if (key is None or not hmac.compare_digest(str(record.get("approvals_hmac", "")), _sign(ck, record, key))
                or approval_binding.canonical(next((m for m in record.get("members", []) if m.get("version") == member.get("version")), None))
                   != approval_binding.canonical(member)):
            return False
        if mode_variant:
            return approval_binding.mode_accepted_valid(key, record, "permit-manifest", page, accepted)
        if accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"]):
            return False
        if accepted["page_sha256"] != hashlib.sha256(approval_binding.canonical(page)).hexdigest():
            return False
        context = accepted["authorization_context"]
        if (not isinstance(accepted["text"], str) or not accepted["text"]
                or not isinstance(context, dict) or context.get("session_id") != page["owner_session"]
                or context.get("prompt_sha256") != approval_binding.digest(accepted["text"])):
            return False
        allowed = {approval_page.plain_line("permit-manifest", str(record["minor"]), accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        if (not approval_binding.capture_context_valid(context)
                                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        return (accepted["text"] in allowed and (not verify_capture
                or approval_binding.consumed_capture_valid(ck._runs_dir(), context, accepted["rendered_at"])))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ObservationUnavailable, approval_page.PageError):
        return False


def check_manifest_permission_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every native writer preserves accepted entries, including a removed member."""
    before = previous.get("members", [])
    after = record.get("members", [])
    if not any(isinstance(m, dict) and "manifest_coordinator_permissions" in m for m in [*before, *after]):
        return
    if (not all(isinstance(m, dict) for m in [*before, *after])
            or len({m.get("version") for m in before}) != len(before)
            or len({m.get("version") for m in after}) != len(after)):
        raise ck.MinorConflict("manifest-permission-invalid-members")
    old = {m.get("version"): m for m in before}
    new = {m.get("version"): m for m in after}
    added = []
    for version in old.keys() | new.keys():
        left = old.get(version, {}).get("manifest_coordinator_permissions", [])
        right = new.get(version, {}).get("manifest_coordinator_permissions", [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) > 1
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left) or len(right) < len(left)):
            raise ck.MinorConflict("manifest-permission-not-append-only")
        for entry in right[len(left):]:
            added.append((version, entry))
    if not added:
        return
    active = ck._MINOR_LEASE.get()
    if len(added) != 1 or not active:
        raise ck.MinorConflict("manifest-permission-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
             "record_sha256": active["expected"]}
    if approval_binding.canonical(active.get("manifest_permission_append")) != approval_binding.canonical(grant):
        raise ck.MinorConflict("manifest-permission-append-not-captured")
    def original(value: dict) -> dict:
        copied = json.loads(json.dumps(value))
        copied.pop("approvals_hmac", None)
        for item in copied["members"]:
            item.pop("manifest_coordinator_permissions", None)
        return copied
    if approval_binding.canonical(original(previous)) != approval_binding.canonical(original(record)):
        raise ck.MinorConflict("manifest-permission-unrelated-record-change")
    page = entry.get("page", {})
    controller = previous.get("implementation_controller") or {"repo_root": previous.get("repo_root")}
    if (page.get("record_sha256") != active["expected"] or page.get("owner_session") != previous.get("session_id")
            or approval_binding.canonical(page.get("controller")) != approval_binding.canonical(controller)
            or version not in old or not _manifest_original_scope(ck, rctx, previous, old[version])
            or not _manifest_permission_valid(ck, rctx, record, new[version], entry, verify_capture=True)):
        raise ck.MinorConflict("manifest-permission-invalid-entry")


@minor_writer
def cmd_record_permit_manifest(ck: ModuleType, args: argparse.Namespace) -> int:
    """Capture one dormant publication duty; preserve every original worker claim."""
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    page = manifest_permission_page(ck, rctx, args.minor, record, args.member)

    def apply(rec: dict, decision: dict, mode: object, at: str) -> tuple[str, tuple[str, dict]]:
        accepted = approval_binding.mode_accepted(ck._secret(create=False) or b'', 'permit-manifest', page, decision, mode, at)
        entry = {'page': page, 'accepted': accepted}
        next(m for m in rec['members'] if m['version'] == args.member).setdefault(
            'manifest_coordinator_permissions', []).append(entry)
        grant = {'member': args.member, 'entry_sha256': hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
                 'record_sha256': page['record_sha256']}
        return (f'PERMITTED dormant manifest coordinator duty {args.member}', ('manifest_permission_append', grant))

    routed = _mode_route_minor(ck, rctx, args.minor, args, record, 'permit-manifest', apply)
    if routed is not None:
        return routed
    consumed = _consume(ck, rctx, args.minor, "permit-manifest", page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    entry = {"page": page, "accepted": {"at": ck._now(),
             "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    member = next(m for m in record["members"] if m["version"] == args.member)
    member.setdefault("manifest_coordinator_permissions", []).append(entry)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["manifest_permission_append"] = {"member": args.member,
                                          "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
                                          "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("manifest_permission_append", None)
    print(f"PERMITTED dormant manifest coordinator duty {args.member}")
    return 0

V415_OUTPUT_PERMISSION = "v415_coordinator_permissions"
V415_CI_READ_CORRECTION = "v415_ci_read_corrections"
_V415_MANIFEST_OUTPUTS = {"MANIFEST.sha256", "scripts/lib/installer/legacy_fingerprints.json"}
_V415_HANDBOOKS = "(?:overview|distribution|completion)"


def _v415_output_paths(rctx: RepoContext, version: str, value: object) -> list[str]:
    """Fixed artifact classes, never permission inferred from a directory or manifest."""
    if not isinstance(value, dict) or set(value) != {"write_paths"} or not isinstance(value["write_paths"], list):
        raise MinorMalformed("v415-outputs-invalid-input")
    paths = sorted(_literal_path(rctx.root, p) for p in value["write_paths"])
    if not paths or len({p.casefold() for p in paths}) != len(paths):
        raise MinorMalformed("v415-outputs-empty-or-duplicate")
    for path in paths:
        handbook = (path in {"docs/handbooks/handbooks.json", "docs/handbooks/README.md"}
                    or re.fullmatch(r"docs/handbooks/" + _V415_HANDBOOKS + r"\.html(?:\.build\.json)?", path)
                    or re.fullmatch(r"docs/handbooks/_sources/" + _V415_HANDBOOKS
                                    + r"/(?:model\.json|source\.md|design\.css|evidence\.json|[a-z0-9][a-z0-9-]*-composition\.html)", path)
                    or re.fullmatch(re.escape("docs/releases/v4/v4.15/development/evidence/" + version + "-handbooks/")
                                    + r"[A-Za-z0-9][A-Za-z0-9._-]*\.(?:md|json|log|png)", path))
        if path.endswith("/") or _sensitive_write(rctx, path, []) or (path not in _V415_MANIFEST_OUTPUTS and not handbook):
            raise MinorMalformed("v415-outputs-outside-artifact-classes")
    return paths


def _record_for_v415_permission(ck: ModuleType, rctx: RepoContext, token: str, session: str) -> dict | int:
    """Only approval-not-covered may bootstrap its own bounded permission round."""
    state = load_minor(ck, rctx, token, None if session == "auto" else session, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    record = state.record
    if record is not None and state.forced:
        blockers = [b for b in record.get("blockers", []) if isinstance(b, dict) and b.get("open")]
        if (token == "v4.15" and not record.get("pause") and blockers
                and all(b.get("category") == "approval-not-covered" for b in blockers)
                and state.forced[1] == ck.EXIT_BLOCKED):
            return record
    if state.forced:
        print(state.forced[0])
        return state.forced[1]
    if record is None:
        raise ck.Malformed("no live minor run record for this scope and session")
    return record


def _v415_original_scope(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                         paths: list[str], *, base: str | None = None) -> bool:
    """Audit the original union before considering any proposed output additions."""
    worker, status, _ = _worker_context(ck, rctx, record, member, rctx.budget, base=base, canonical_merged=False)
    if worker is None or status != "met":
        return False
    if not v415_index_flags_visible(worker) or not v415_index_flags_visible(rctx):
        return False
    if member.get("start_head"):
        head = rctx._git_out("rev-parse", "HEAD")
        start = rctx._git_out("rev-parse", "--verify", "--quiet", str(member["start_head"]) + "^{commit}")
        # A controller still at the start head carries no work after it. That start head is
        # normally a two-parent pull-request merge, which the merge audit cannot compare to itself.
        if not head or (head != start and _historical_claim_status(rctx, member, head, record, ck) != "met"):
            return False
    for args in (("diff", "--name-only", "--no-renames", "-z", "HEAD", "--"),
                 ("diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD", "--"),
                 ("ls-files", "--others", "--exclude-standard", "-z")):
        rc, out = rctx.run([rctx.git, "-C", str(rctx.root), *args])
        if rc or any(_overlap(p, changed) for p in paths for changed in out.split("\0") if changed):
            return False
    return True


def v415_output_permission_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                                version: str | None, value: object) -> dict:
    """Render/consume the same exact authenticated output additions and original scope."""
    member = next((m for m in record.get("members", []) if m.get("version") == version), None)
    identity = _v415_original_identity(ck, rctx, record, member) if member is not None else None
    if token != "v4.15" or identity is None or not isinstance(member.get("implementation"), dict):
        raise ck.Malformed("v415-outputs-outside-reviewed-identity")
    if member.get("start_head") and not _after_start_outputs(member):
        raise ck.Malformed("v415-outputs-started-member-not-zero")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    try:
        paths = _v415_output_paths(rctx, str(version), value)
    except MinorMalformed as exc:
        raise ck.Malformed(str(exc)) from None
    old = member.get("coordinator_paths", [])
    entries = member.get(V415_OUTPUT_PERMISSION, [])
    if not isinstance(old, list) or not isinstance(entries, list) or any(
            not _v415_output_permission_valid(ck, rctx, record, member, entry) for entry in entries):
        raise ck.Malformed("v415-outputs-invalid-prior-history")
    reserved = [*member["implementation"]["write_paths"], *old,
                *(p for entry in entries for p in entry["page"]["write_paths"])]
    if any(_overlap(path, prior) for path in paths for prior in reserved):
        raise ck.Malformed("v415-outputs-already-covered")
    state, _merge = _merge_commit(ck, rctx, record["repo"], member["source_branch"])
    if state != "not-merged":
        raise ck.Malformed("v415-outputs-publication-unverified")
    if not _v415_original_scope(ck, rctx, record, member, paths):
        raise ck.Malformed("v415-outputs-original-scope-unverified")
    base = rctx._git_out("rev-parse", "HEAD")
    if not base or _coordinator_conflict(ck, rctx, record, member, paths, base):
        raise ck.Malformed("v415-outputs-active-conflict")
    return {"action": "permit-outputs", "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": version, "plan_sha256": ck.plan_hash_text(identity[1].text),
            "implementation_sha256": _manifest_implementation_sha256(member),
            "original_read_paths": list(member["implementation"]["read_paths"]),
            "original_write_paths": list(member["implementation"]["write_paths"]),
            "source_branch": member["source_branch"], "target_branch": member["target_branch"],
            "coordinator_paths": list(old), "start_head": member.get("start_head"), "write_paths": paths}


# Actions whose member-history capture may be a signed mode-authorized entry instead of a captured prompt.
_MODE_CAPTURE_ACTIONS = frozenset({"correct-ci-read"})


def _v415_capture_valid(ck: ModuleType, record: dict, page: dict, accepted: object, action: str,
                         *, verify_capture: bool = False) -> bool:
    """Share the existing historical controller and genuine capture checks across two exact actions."""
    try:
        mode_variant = (action in _MODE_CAPTURE_ACTIONS and isinstance(accepted, dict)
                        and accepted.get("origin") == "mode-authorized")
        fields = approval_binding.MODE_ENTRY_FIELDS if mode_variant else {
            "at", "page_sha256", "round_nonce", "code", "rendered_at", "text",
            "allow_short_reply", "authorization_context"}
        if not isinstance(accepted, dict) or set(accepted) != fields:
            return False
        controller = page["controller"]
        current_controller = record.get("implementation_controller") or {"repo_root": record.get("repo_root")}
        generation = controller.get("generation", 0) if isinstance(controller, dict) else None
        legacy_fields = {"repo_root", "git_common_dir"}
        transferred_fields = legacy_fields | {"origin_root", "origin_record_key", "generation", "previous_root", "head", "at"}
        if (not isinstance(controller, dict) or type(generation) is not int or generation < 0
                or set(controller) not in ({"repo_root"}, legacy_fields, transferred_fields)
                or (bool(generation) != (set(controller) == transferred_fields))
                or generation > current_controller.get("generation", 0)
                or (controller.get("origin_root") or controller.get("repo_root")) != record.get("repo_root")
                or not isinstance(controller.get("repo_root"), str) or not Path(controller["repo_root"]).is_absolute()
                or ("git_common_dir" in controller and (not isinstance(controller["git_common_dir"], str)
                    or not Path(controller["git_common_dir"]).is_absolute()))
                or (generation and (not all(isinstance(controller[k], str) and controller[k]
                                              for k in transferred_fields - {"generation"})
                    or re.fullmatch(r"[0-9a-f]{40}", controller["head"]) is None
                    or controller["origin_record_key"] != ck.record_key(Path(record["repo_root"]), record["repo"].lower(), "minor:v4.15")))
                or (generation == current_controller.get("generation", 0)
                    and approval_binding.canonical(controller) != approval_binding.canonical(current_controller))):
            return False
        key = ck._secret(create=False)
        if mode_variant:
            return (key is not None and re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"])) is not None
                    and approval_binding.mode_accepted_valid(key, record, action, page, accepted))
        if (key is None or not isinstance(accepted["text"], str) or not accepted["text"]
                or not isinstance(accepted["round_nonce"], str) or not re.fullmatch(r"[0-9a-f]{32}", accepted["round_nonce"])
                or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or accepted["page_sha256"] != hashlib.sha256(approval_binding.canonical(page)).hexdigest()
                or not isinstance(accepted["at"], str) or not accepted["at"]
                or type(accepted["allow_short_reply"]) is not bool):
            return False
        context = accepted["authorization_context"]
        if (not isinstance(context, dict) or not approval_binding.capture_context_valid(context)
                or not isinstance(page["owner_session"], str) or not page["owner_session"]
                or context["session_id"] != page["owner_session"] or context["prompt_sha256"] != approval_binding.digest(accepted["text"])
                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        allowed = {approval_page.plain_line(action, "v4.15", accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        return accepted["text"] in allowed and (not verify_capture or approval_binding.consumed_capture_valid(
            ck._runs_dir(), context, accepted["rendered_at"]))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ObservationUnavailable, ck.MinorConflict, approval_page.PageError):
        return False


def _v415_output_permission_valid(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                                   entry: object, *, verify_capture: bool = False) -> bool:
    """Historical capture survives legitimate continuation, handoff and archive updates."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        if (not isinstance(page, dict) or set(page) != {
                "action", "scope", "record_nonce", "repo", "controller", "owner_session", "record_sha256", "member",
                "plan_sha256", "implementation_sha256", "original_read_paths", "original_write_paths", "source_branch",
                "target_branch", "coordinator_paths", "start_head", "write_paths"}
                or not isinstance(accepted, dict) or set(accepted) != {"at", "page_sha256", "round_nonce", "code",
                    "rendered_at", "text", "allow_short_reply", "authorization_context"}):
            return False
        identity = _v415_original_identity(ck, rctx, record, member)
        implementation = member.get("implementation")
        if (identity is None or not isinstance(implementation, dict) or page["action"] != "permit-outputs"
                or page["scope"] != {"kind": "minor", "minor": "v4.15"} or page["record_nonce"] != record["nonce"]
                or page["repo"] != record["repo"] or page["member"] != member["version"]
                or page["plan_sha256"] != ck.plan_hash_text(identity[1].text)
                or page["implementation_sha256"] != _manifest_implementation_sha256(member)
                or page["original_read_paths"] != implementation["read_paths"]
                or page["original_write_paths"] != implementation["write_paths"]
                or page["source_branch"] != member["source_branch"] or page["target_branch"] != member["target_branch"]
                or page["write_paths"] != _v415_output_paths(rctx, member["version"], {"write_paths": page["write_paths"]})):
            return False
        old = page["coordinator_paths"]
        current = member.get("coordinator_paths", [])
        if (not isinstance(old, list) or any(not isinstance(p, str) for p in old)
                or not isinstance(current, list) or current[:len(old)] != old
                or len(set(old)) != len(old) or set(old) & set(page["write_paths"])):
            return False
        start = page["start_head"]
        if start is not None and (not _after_start_outputs(member) or start != member.get("start_head")
                                   or re.fullmatch(r"[0-9a-f]{40,64}", str(start)) is None):
            return False
        if member.get("start_head") and not all(p in current for p in page["write_paths"]):
            return False
        return _v415_capture_valid(ck, record, page, accepted, "permit-outputs", verify_capture=verify_capture)
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ObservationUnavailable, ck.MinorConflict, approval_page.PageError):
        return False


def check_v415_compatibility_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Preserve accepted history; a captured append may change exactly its entry and suffix."""
    _check_v415_ci_read_write(ck, rctx, previous, record)
    before, after = previous.get("members", []), record.get("members", [])
    active = ck._MINOR_LEASE.get()
    appending = active is not None and "v415_output_append" in active
    if not appending and not any(isinstance(m, dict) and V415_OUTPUT_PERMISSION in m for m in [*before, *after]):
        return
    if (not all(isinstance(m, dict) for m in [*before, *after])
            or len({m.get("version") for m in before}) != len(before)
            or len({m.get("version") for m in after}) != len(after)):
        raise ck.MinorConflict("v415-compatibility-invalid-members")
    old, new = ({m.get("version"): m for m in members} for members in (before, after))
    added = []
    for version in old.keys() | new.keys():
        left, right = old.get(version, {}).get(V415_OUTPUT_PERMISSION, []), new.get(version, {}).get(V415_OUTPUT_PERMISSION, [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) < len(left)
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left)):
            raise ck.MinorConflict("v415-compatibility-not-append-only")
        if left and (version not in new or approval_binding.canonical(old[version].get("implementation"))
                     != approval_binding.canonical(new[version].get("implementation"))):
            raise ck.MinorConflict("v415-compatibility-original-claims-changed")
        added.extend((version, entry) for entry in right[len(left):])
    if not added:
        if appending:
            raise ck.MinorConflict("v415-compatibility-captured-append-missing")
        for version, member in old.items():
            if not member.get(V415_OUTPUT_PERMISSION):
                continue
            candidate = new[version]
            if any(candidate.get(k) != member.get(k) for k in ("source_branch", "target_branch")):
                raise ck.MinorConflict("v415-compatibility-identity-changed")
            if member.get("start_head") or not candidate.get("start_head"):
                if (candidate.get("start_head") != member.get("start_head")
                        or candidate.get("coordinator_paths", []) != member.get("coordinator_paths", [])):
                    raise ck.MinorConflict("v415-compatibility-coordinator-state-changed")
                continue
            active = ck._MINOR_LEASE.get()
            activation = {"member": version, "head": candidate["start_head"],
                          "paths": candidate.get("coordinator_paths", []), "record_sha256": active["expected"] if active else None}
            if (not active or approval_binding.canonical(active.get("v415_output_activation")) != approval_binding.canonical(activation)
                    or not _v415_output_activation(ck, rctx, previous, member, activation["paths"], activation["head"])):
                raise ck.MinorConflict("v415-compatibility-activation-not-native")
            restored = json.loads(json.dumps(record))
            target = next(m for m in restored["members"] if m["version"] == version)
            for key in ("start_head", "started", "coordinator_paths"):
                if key in member:
                    target[key] = member[key]
                else:
                    target.pop(key, None)
            restored.pop("approvals_hmac", None)
            original = json.loads(json.dumps(previous))
            original.pop("approvals_hmac", None)
            if approval_binding.canonical(restored) != approval_binding.canonical(original):
                raise ck.MinorConflict("v415-compatibility-unrelated-activation-change")
        return
    if len(added) != 1 or not active:
        raise ck.MinorConflict("v415-compatibility-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
             "record_sha256": active["expected"]}
    if (version not in old or version not in new
            or approval_binding.canonical(active.get("v415_output_append")) != approval_binding.canonical(grant)):
        raise ck.MinorConflict("v415-compatibility-append-not-captured")
    restored = json.loads(json.dumps(record))
    target = next(m for m in restored["members"] if m.get("version") == version)
    target[V415_OUTPUT_PERMISSION].pop()
    if V415_OUTPUT_PERMISSION not in old[version]:
        target.pop(V415_OUTPUT_PERMISSION)
    page = entry.get("page", {})
    if old[version].get("start_head"):
        expected_paths = [*old[version].get("coordinator_paths", []), *page.get("write_paths", [])]
        if not _after_start_outputs(old[version]) or target.get("coordinator_paths") != expected_paths:
            raise ck.MinorConflict("v415-compatibility-invalid-coordinator-append")
        if "coordinator_paths" in old[version]:
            target["coordinator_paths"] = old[version]["coordinator_paths"]
        else:
            target.pop("coordinator_paths", None)
    restored.pop("approvals_hmac", None)
    original = json.loads(json.dumps(previous))
    original.pop("approvals_hmac", None)
    if approval_binding.canonical(restored) != approval_binding.canonical(original):
        raise ck.MinorConflict("v415-compatibility-unrelated-record-change")
    if (page.get("record_sha256") != active["expected"] or page.get("owner_session") != previous.get("session_id")
            or approval_binding.canonical(page.get("controller")) != approval_binding.canonical(
                previous.get("implementation_controller") or {"repo_root": previous.get("repo_root")})
            or page.get("start_head") != old[version].get("start_head")
            or page.get("coordinator_paths") != old[version].get("coordinator_paths", [])
            or not _v415_original_scope(ck, rctx, previous, old[version], page.get("write_paths", []))
            or _coordinator_conflict(ck, rctx, previous, old[version], page.get("write_paths", []), rctx._git_out("rev-parse", "HEAD"))
            or not _v415_output_permission_valid(ck, rctx, record, new[version], entry, verify_capture=True)):
        raise ck.MinorConflict("v415-compatibility-invalid-entry")


def _v415_output_activation(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                             coordinator_paths: list[str], base: str) -> bool:
    """An ordinary ordered start activates all dormant exact additions after a fresh audit."""
    entries = member.get(V415_OUTPUT_PERMISSION, [])
    if not entries:
        return True
    if not isinstance(entries, list) or any(not _v415_output_permission_valid(ck, rctx, record, member, e) for e in entries):
        return False
    paths = sorted({p for entry in entries for p in entry["page"]["write_paths"]})
    return (all(p in coordinator_paths for p in paths)
            and (bool(member.get("start_head")) or _v415_original_scope(ck, rctx, record, member, paths, base=base))
            and not _coordinator_conflict(ck, rctx, record, member, coordinator_paths, base))


@minor_writer
def cmd_record_permit_outputs(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine exact-output decision without clearing blockers or changing claims."""
    rctx = repo_context(ck, args)
    record = _record_for_v415_permission(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, rctx, args.minor, args, record, "permit-outputs")
    if routed is not None:
        return routed
    try:
        value = json.loads(Path(args.outputs).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ck.Malformed("v415-outputs-unreadable-input") from None
    page = v415_output_permission_page(ck, rctx, args.minor, record, args.member, value)
    consumed = _consume(ck, rctx, args.minor, "permit-outputs", page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    member = next(m for m in record["members"] if m["version"] == args.member)
    member.setdefault(V415_OUTPUT_PERMISSION, []).append(entry)
    if member.get("start_head"):
        member["coordinator_paths"] = [*member.get("coordinator_paths", []), *page["write_paths"]]
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["v415_output_append"] = {"member": args.member,
        "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("v415_output_append", None)
    print(f"PERMITTED {'active' if member.get('start_head') else 'dormant'} coordinator outputs {args.member}")
    return 0


def v415_index_flags_visible(rctx: RepoContext) -> bool:
    """A clean status proves freshness only when tracked edits cannot be hidden by index flags."""
    try:
        rc, flags = rctx.run([rctx.git, "-C", str(rctx.root), "ls-files", "-v", "-z"])
    except (OSError, ObservationUnavailable):
        return False
    if rc != 0 or not isinstance(flags, str) or (flags and not flags.endswith("\0")):
        return False
    return all(len(row) > 2 and row[1] == " " and row[0].isupper() and row[0] != "S"
               for row in flags.split("\0")[:-1])


def _v415_ci_checkpoint(ck: ModuleType, rctx: RepoContext, record: dict, member: dict) -> bool:
    """Require the original registered worker's exact clean reviewed commit, not a later descendant."""
    rule = _ci_read_rule(member)
    if rule is None:
        return False
    worker, status, retired = _worker_context(ck, rctx, record, member, rctx.budget, canonical_merged=False)
    if worker is None or status != "met" or retired:
        return False
    rc, dirty = worker.run([worker.git, "-C", str(worker.root), "status", "--porcelain", "--untracked-files=all"])
    return (rc == 0 and not dirty and worker._git_out("rev-parse", "HEAD") == rule["checkpoint"]
            and _ancestor(worker, member["implementation"]["base_head"], rule["checkpoint"]) == "met"
            and _v415_original_scope(ck, rctx, record, member, [rule["path"]]))


def v415_ci_read_correction_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                                  version: str | None) -> dict:
    """One separately captured reservation correction; the full original implementation is immutable."""
    member = next((m for m in record.get("members", []) if m.get("version") == version), None)
    identity = _v415_original_identity(ck, rctx, record, member) if member is not None else None
    implementation = member.get("implementation") if member else None
    rule = (_identity_rules(ck, identity) or {}).get("ci_read_correction")
    if (token != "v4.15" or rule is None or identity is None or not isinstance(implementation, dict)
            or member.get("start_head") or member.get(V415_CI_READ_CORRECTION)
            or rule["path"] not in implementation["read_paths"]):
        raise ck.Malformed("v415-ci-read-outside-reviewed-identity")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    if not _v415_ci_checkpoint(ck, rctx, record, member):
        raise ck.Malformed("v415-ci-read-checkpoint-unverified")
    return {"action": "correct-ci-read", "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": version, "plan_sha256": ck.plan_hash_text(identity[1].text),
            "implementation_sha256": _manifest_implementation_sha256(member),
            "original_read_paths": list(implementation["read_paths"]),
            "original_write_paths": list(implementation["write_paths"]),
            "source_branch": member["source_branch"], "target_branch": member["target_branch"],
            "start_head": None, "path": rule["path"], "checkpoint": rule["checkpoint"]}


def _v415_ci_read_valid(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                         entry: object, *, verify_capture: bool = False) -> bool:
    """Validate immutable historical identity; current checkpoint freshness is a separate predicate."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        identity = _v415_original_identity(ck, rctx, record, member)
        implementation = member.get("implementation")
        rule = (_identity_rules(ck, identity) or {}).get("ci_read_correction")
        if (not isinstance(page, dict) or set(page) != {"action", "scope", "record_nonce", "repo", "controller",
                "owner_session", "record_sha256", "member", "plan_sha256", "implementation_sha256",
                "original_read_paths", "original_write_paths", "source_branch", "target_branch", "start_head", "path", "checkpoint"}
                or identity is None or not isinstance(implementation, dict) or rule is None
                or page["action"] != "correct-ci-read" or page["scope"] != {"kind": "minor", "minor": "v4.15"}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or page["member"] != member["version"] or page["path"] != rule["path"]
                or page["checkpoint"] != rule["checkpoint"] or page["start_head"] is not None
                or page["plan_sha256"] != ck.plan_hash_text(identity[1].text)
                or page["implementation_sha256"] != _manifest_implementation_sha256(member)
                or page["original_read_paths"] != implementation["read_paths"]
                or page["original_write_paths"] != implementation["write_paths"]
                or rule["path"] not in implementation["read_paths"]
                or page["source_branch"] != member["source_branch"] or page["target_branch"] != member["target_branch"]):
            return False
        return _v415_capture_valid(ck, record, page, accepted, "correct-ci-read", verify_capture=verify_capture)
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ck.MinorConflict):
        return False


def effective_read_paths(ck: ModuleType, rctx: RepoContext, record: dict, member: dict,
                          candidate_state: dict | None = None) -> list[str]:
    """Subtract one exact literal only while the authenticated correction is fresh and dormant."""
    reads = member["implementation"]["read_paths"]
    entries = member.get(V415_CI_READ_CORRECTION, [])
    state = candidate_state if candidate_state is not None else member
    rule = _ci_read_rule(member)
    if (rule is not None and not member.get("start_head") and not state.get("start_head")
            and isinstance(entries, list) and len(entries) == 1
            and _v415_ci_read_valid(ck, rctx, record, member, entries[0])
            and _v415_ci_checkpoint(ck, rctx, record, member)):
        return [path for path in reads if path != rule["path"]]
    if not member.get("start_head") and not state.get("start_head"):
        released = _read_correction_paths(ck, record, member)
        if released:
            return [path for path in reads if path not in released]
    return list(reads)


def _v415_ci_read_restore(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, head: str) -> bool:
    """The ordinary ordered start restores raw reads only after .2 and .3 independently integrate."""
    entries = member.get(V415_CI_READ_CORRECTION, [])
    if (not isinstance(entries, list) or len(entries) != 1
            or not _v415_ci_read_valid(ck, rctx, record, member, entries[0])):
        return False
    rule = _ci_read_rule(member)
    if rule is None:
        return False
    members = {m["version"]: m for m in ordered_members(record)}
    if any(version not in members or not _merged_on_base(ck, rctx, record, members[version], head)
           for version in rule["restore_after"]):
        return False
    candidate = {**member, "start_head": head}
    reads = effective_read_paths(ck, rctx, record, member, candidate)
    if reads != member["implementation"]["read_paths"]:
        return False
    for other in members.values():
        if other["version"] == member["version"] or _merged_on_base(ck, rctx, record, other, head):
            continue
        implementation = other.get("implementation")
        if implementation and any(_overlap(w, p) for w in [*implementation["write_paths"], *other.get("coordinator_paths", [])]
                                  for p in reads):
            return False
    return True


def _check_v415_ci_read_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every writer preserves original claims and history; a genuine consume appends exactly one entry."""
    before, after = previous.get("members", []), record.get("members", [])
    active = ck._MINOR_LEASE.get()
    appending = active is not None and "v415_ci_read_append" in active
    if not appending and not any(isinstance(m, dict) and V415_CI_READ_CORRECTION in m for m in [*before, *after]):
        return
    if (not all(isinstance(m, dict) for m in [*before, *after])
            or len({m.get("version") for m in before}) != len(before)
            or len({m.get("version") for m in after}) != len(after)):
        raise ck.MinorConflict("v415-ci-read-invalid-members")
    old, new = ({m.get("version"): m for m in members} for members in (before, after))
    added = []
    for version in old.keys() | new.keys():
        left = old.get(version, {}).get(V415_CI_READ_CORRECTION, [])
        right = new.get(version, {}).get(V415_CI_READ_CORRECTION, [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) > 1 or len(right) < len(left)
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left)):
            raise ck.MinorConflict("v415-ci-read-not-append-only")
        if left:
            if (version not in new or approval_binding.canonical(old[version].get("implementation"))
                    != approval_binding.canonical(new[version].get("implementation"))
                    or any(old[version].get(k) != new[version].get(k) for k in ("source_branch", "target_branch"))):
                raise ck.MinorConflict("v415-ci-read-original-claims-changed")
            if (old[version].get("start_head") == new[version].get("start_head")
                    and old[version].get("coordinator_paths", []) != new[version].get("coordinator_paths", [])):
                raise ck.MinorConflict("v415-ci-read-coordinator-state-changed")
            if old[version].get("start_head") != new[version].get("start_head"):
                restore = {"member": version, "head": new[version].get("start_head"), "record_sha256": active["expected"] if active else None}
                if (old[version].get("start_head") or not restore["head"] or not active
                        or approval_binding.canonical(active.get("v415_ci_read_restore")) != approval_binding.canonical(restore)
                        or not _v415_ci_read_restore(ck, rctx, previous, old[version], restore["head"])):
                    raise ck.MinorConflict("v415-ci-read-restore-not-native")
                restored = json.loads(json.dumps(record))
                target = next(m for m in restored["members"] if m["version"] == version)
                for key in ("start_head", "started", "coordinator_paths"):
                    if key in old[version]:
                        target[key] = old[version][key]
                    else:
                        target.pop(key, None)
                original = json.loads(json.dumps(previous))
                restored.pop("approvals_hmac", None)
                original.pop("approvals_hmac", None)
                if approval_binding.canonical(restored) != approval_binding.canonical(original):
                    raise ck.MinorConflict("v415-ci-read-unrelated-restore-change")
        added.extend((version, entry) for entry in right[len(left):])
    if not added:
        if appending:
            raise ck.MinorConflict("v415-ci-read-captured-append-missing")
        return
    if len(added) != 1 or not active:
        raise ck.MinorConflict("v415-ci-read-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(), "record_sha256": active["expected"]}
    if (version not in old or version not in new
            or approval_binding.canonical(active.get("v415_ci_read_append")) != approval_binding.canonical(grant)):
        raise ck.MinorConflict("v415-ci-read-append-not-captured")
    restored = json.loads(json.dumps(record))
    target = next(m for m in restored["members"] if m["version"] == version)
    target[V415_CI_READ_CORRECTION].pop()
    if V415_CI_READ_CORRECTION not in old[version]:
        target.pop(V415_CI_READ_CORRECTION)
    original = json.loads(json.dumps(previous))
    restored.pop("approvals_hmac", None)
    original.pop("approvals_hmac", None)
    if approval_binding.canonical(restored) != approval_binding.canonical(original):
        raise ck.MinorConflict("v415-ci-read-unrelated-record-change")
    page = entry.get("page", {})
    if (not _v415_ci_read_valid(ck, rctx, record, new[version], entry, verify_capture=True)
            or page.get("record_sha256") != active["expected"] or page.get("owner_session") != previous.get("session_id")
            or approval_binding.canonical(page.get("controller")) != approval_binding.canonical(
                previous.get("implementation_controller") or {"repo_root": previous.get("repo_root")})
            or not _v415_ci_checkpoint(ck, rctx, previous, old[version])):
        raise ck.MinorConflict("v415-ci-read-invalid-entry")


@minor_writer
def cmd_record_correct_ci_read(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume the separate genuine correction without modifying a single original claim."""
    rctx = repo_context(ck, args)
    record = _record_for_v415_permission(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    page = v415_ci_read_correction_page(ck, rctx, args.minor, record, args.member)

    def apply(rec: dict, decision: dict, mode: object, at: str) -> tuple[str, tuple[str, dict]]:
        accepted = approval_binding.mode_accepted(
            ck._secret(create=False) or b'', 'correct-ci-read', page, decision, mode, at)
        entry = {'page': page, 'accepted': accepted}
        next(m for m in rec['members'] if m['version'] == args.member).setdefault(
            V415_CI_READ_CORRECTION, []).append(entry)
        grant = {'member': args.member, 'entry_sha256': hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
                 'record_sha256': page['record_sha256']}
        return (f'CORRECTED dormant CI read reservation {args.member}', ('v415_ci_read_append', grant))

    routed = _mode_route_minor(ck, rctx, args.minor, args, record, 'correct-ci-read', apply)
    if routed is not None:
        return routed
    consumed = _consume(ck, rctx, args.minor, "correct-ci-read", page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    member = next(m for m in record["members"] if m["version"] == args.member)
    member.setdefault(V415_CI_READ_CORRECTION, []).append(entry)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["v415_ci_read_append"] = {"member": args.member,
        "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("v415_ci_read_append", None)
    print(f"CORRECTED dormant CI read reservation {args.member}")
    return 0


# --------------------------------------------------------------------------- known-gaps ledgers
#
# The rules below (which items are open, which migrations count, which files are in
# scope) are owned by the completion contract, "Minor gaps and archive". The
# executor that writes migrations and archives a minor is the sibling minor_close.py.

# Every layout a known-gaps ledger can live in, active first.
LEDGER_LAYOUTS = (
    ("docs/releases/v{M}/v{M}.{m}/known-gaps.md", "active"),
    ("docs/v{M}/v{M}.{m}/known-gaps.md", "active"),
    ("docs/versions/v{M}/v{M}.{m}/known-gaps.md", "active"),
    ("docs/v{M}.{m}/known-gaps.md", "active"),
    ("docs/archives/v{M}/v{M}.{m}/known-gaps.md", "archive"),
    ("docs/archive/v{M}/v{M}.{m}/known-gaps.md", "archive"),
    ("docs/archive/versions/v{M}/v{M}.{m}/known-gaps.md", "archive"),
)
LEDGER_GLOBS = (
    "docs/releases/v*/v*/known-gaps.md",
    "docs/v*/v*/known-gaps.md",
    "docs/versions/v*/v*/known-gaps.md",
    "docs/v*/known-gaps.md",
    "docs/archives/v*/v*/known-gaps.md",
    "docs/archive/v*/v*/known-gaps.md",
    "docs/archive/versions/v*/v*/known-gaps.md",
)
# The active trees a minor archive moves from (canonical first) and the one it moves to.
ACTIVE_TREES = ("docs/releases/v{M}/v{M}.{m}", "docs/v{M}/v{M}.{m}", "docs/versions/v{M}/v{M}.{m}", "docs/v{M}.{m}")
ARCHIVE_TREE = "docs/archives/v{M}/v{M}.{m}"

_MINOR_DIR_RE = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\Z", re.ASCII)
# An ATX heading per CommonMark: up to three spaces, 1-6 `#`, and an optional closing run.
_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")
GAP_ID = r"[A-Z]{2,4}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
# An item heading: `#### WN-3: title`, `##### WN-3 - title`, `### WN-D ...`, `#### DF-v24 ...`.
LEDGER_ITEM_RE = re.compile(r"^(?P<id>(?P<kind>[A-Z]{2,4})-(?P<num>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*))(?![A-Za-z0-9-])(?P<title>.*)$")
# Text that starts like an item id; a heading or row like this that does not parse as an
# item makes the ledger unreadable for the verdict rather than silently skipped.
_ITEM_LIKE_RE = re.compile(r"^\*{0,2}\[?[A-Z]{2,4}-[A-Za-z0-9]")
_ROW_RE = re.compile(r"^\s{0,3}(?:[-*+]\s+|\d+[.)]\s+|\|\s*)(?P<rest>.*)$")
# Fields a gap entry carries: the tracker's entry template and the carry-forward contract.
# A heading outside every item whose own text holds two of them is a gap that lost its id;
# grouping and checkpoint headings in real ledgers carry at most one.
_GAP_FIELD_RE = re.compile(
    r"^\s{0,3}(?:[-*+]\s+)?\*\*(?P<field>Source phase|Plan reference|Reason|Suggested next step|Owner"
    r"|Owner and next step|Severity|Blocker|Acceptance|Proving command|Current state|Reason it is open"
    r"|Migrated from|Carried from)\*\*\s*:",
    re.IGNORECASE,
)
_CLOSURE_WORD_RE = re.compile(r"\b(?:RESOLVED|CLOSED)\b")
MIGRATED_RE = re.compile(r"\s-{1,2}\s*MIGRATED to (?P<target>v\d+\.\d+\.\d+)\s*$")
# The tracker's RESOLVED marker and the CLOSED marker archive reconciliation writes,
# either as the heading's status prefix (`NI-1 - CLOSED: ...`) or at its end, optionally
# followed by a date or a short parenthetical (`... - RESOLVED 2026-09-22`).
_RESOLVED_END_RE = re.compile(
    r"\s-{1,2}\s*(?:RESOLVED|CLOSED)(?:\s+\d{4}-\d{2}-\d{2})?(?:\s*\([^()]*\))?\s*$"
)
_RESOLVED_PREFIX_RE = re.compile(r"^\s*(?::\s*)?-{1,2}\s*(?:RESOLVED|CLOSED)\b")
MIGRATED_FROM_RE = re.compile(
    r"\*\*Migrated from\*\*:\s*(?P<minor>v\d+\.\d+)(?:\.\d+)?#(?P<id>" + GAP_ID + r")(?![A-Za-z0-9-])(?P<rest>[^\n]*)"
)
MIGRATION_REASON_RE = re.compile(r"\(reason:\s*(?P<reason>[a-z-]+)")
MIGRATION_REASONS = ("vendor-feature", "user-credential", "user-deferred")
_OPEN_ITEMS_LINE_RE = re.compile(r"^\*\*Open items\*\*\s*:\s*(\d+)\s*$", re.MULTILINE | re.IGNORECASE)
_SEVERITY_RE = re.compile(r"\*\*Severity\*\*:\s*`?(high|critical)\b", re.IGNORECASE)
_SECURITY_FIELD_RE = re.compile(r"\*\*Security\*\*:\s*(?!no\b|none\b|n/a\b)\S", re.IGNORECASE)
_SECURITY_WORD_RE = re.compile(r"\bsecurity\b", re.IGNORECASE)


def fence_mask(lines: list[str]) -> tuple[list[bool], bool]:
    """(inside a fenced code block, per line; a fence is still open at the end).

    CommonMark fences: an opener is up to three spaces then at least three backticks or
    tildes, and a backtick opener's info string may not contain a backtick; the closer
    uses the same character, is at least as long as the opener, and carries nothing
    but trailing whitespace. The opener and closer lines count as inside. This is the
    one implementation the ledger parser and the archive's reference repair share.
    """
    mask = [False] * len(lines)
    fence: tuple[str, int] | None = None
    for index, raw in enumerate(lines):
        line = raw.rstrip("\r\n").lstrip("\ufeff") if index == 0 else raw.rstrip("\r\n")
        if fence is None:
            opener = _FENCE_OPEN_RE.match(line)
            if opener and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
                fence = (opener.group(1)[0], len(opener.group(1)))
                mask[index] = True
            continue
        mask[index] = True
        closer = _FENCE_CLOSE_RE.match(line)
        if closer and closer.group(1)[0] == fence[0] and len(closer.group(1)) >= fence[1]:
            fence = None
    return mask, fence is not None


def resolved_title(title: str) -> bool:
    return bool(_RESOLVED_END_RE.search(title) or _RESOLVED_PREFIX_RE.match(title))


@dataclass
class GapItem:
    gid: str  # "WN-3"
    kind: str  # "WN"
    title: str  # the heading text after the id
    state: str  # "open", "resolved", or "migrated"
    target: str | None  # "v0.6.0" for a migrated item
    section: str  # the enclosing `## ` heading text
    subsection: str  # the enclosing non-item `### ` heading text
    level: int  # 3 to 6
    start: int  # offset of the heading line
    heading_end: int  # offset just past the heading text (before any closing `#` run)
    end: int  # offset just past the item's block
    body: str  # the block after the heading line

    def provenance(self) -> list[tuple[str, str, str | None]]:
        """Every `**Migrated from**: <minor>#<id>` line as (minor, id, reason)."""
        found: list[tuple[str, str, str | None]] = []
        for match in MIGRATED_FROM_RE.finditer(self.body):
            reason = MIGRATION_REASON_RE.search(match.group("rest"))
            found.append((match.group("minor"), match.group("id"), reason.group("reason") if reason else None))
        return found

    def sensitive(self) -> bool:
        """Security or high-severity: migrates only when the approval names it individually.

        Leans to True: a legacy title tagged P0 or P1, a heading or enclosing
        subsection naming security, a `**Security**` field, or a `**Severity**`
        of high or critical.
        """
        return bool(self.sensitivity_reasons())

    def sensitivity_reasons(self) -> list[str]:
        """Each reason this item reads as security or high-severity, in plain words."""
        reasons: list[str] = []
        legacy = legacy_title(self.title)
        if legacy is not None and (legacy['priority'] in {'0', '1'} or re.search(r'\.P[01]\.', legacy['raw'])):
            reasons.append("legacy priority P0 or P1 in its title")
        if _SECURITY_WORD_RE.search(self.title):
            reasons.append("its title names security")
        if _SECURITY_WORD_RE.search(self.subsection):
            reasons.append("its section names security")
        if _SECURITY_FIELD_RE.search(self.body):
            reasons.append("it has a Security field")
        if _SEVERITY_RE.search(self.body):
            reasons.append("its Severity is high or critical")
        return reasons


@dataclass
class Ledger:
    path: Path
    rel: str
    minor: tuple[int, int]
    layout: str  # "active" or "archive"
    text: str
    items: list[GapItem]
    problems: list[str] = field(default_factory=list)  # why the ledger cannot be read reliably

    def token(self) -> str:
        return "v{}.{}".format(*self.minor)


def _header(text: str, lines: list[str], mask: list[bool]) -> str:
    """The file header: everything before the first level-1 or level-2 heading outside code."""
    pos = 0
    for index, line in enumerate(lines):
        match = None if mask[index] else _HEADING_RE.match(line.rstrip("\r\n"))
        if match and len(match.group(1)) == 2:
            return text[:pos]
        pos += len(line)
    return text


def ledger_header(text: str) -> str:
    lines = text.splitlines(keepends=True)
    return _header(text, lines, fence_mask(lines)[0])


_LEGACY_RAW_ID = r"(?:T[0-9]{3,}|[1-9][0-9]*(?:\.(?:[1-9][0-9]*(?:-[1-9][0-9]*)?|x))?)\.P[0-3]\.[A-Z]{1,3}"
_LEGACY_KIND = r"(?:NI|DF|BG|WN|MT|QG)"
_LEGACY_ITEM_RE = re.compile(
    r"^(?P<raw>" + _LEGACY_RAW_ID + r")\s+--\s+(?P<name>.+)\s+\("
    r"(?P<kind>" + _LEGACY_KIND + r")(?P<extra>(?:,\s*" + _LEGACY_KIND + r")*),\s*"
    r"P(?P<priority>[0-3])\)(?P<status>(?:\s+-{1,2}\s*(?:MIGRATED to v[0-9]+\.[0-9]+\.[0-9]+|RESOLVED|CLOSED))?)$"
)
_LEGACY_CLOSED_RE = re.compile(
    r"^(?:T[0-9]{3,}|[1-9][0-9]*)(?:\.[A-Za-z0-9-]+)+\s+--\s+.+\s+"
    r"\((?:NI -- already resolved|resolved in Phase [0-9]+)\)$"
)


def legacy_title(title: str) -> re.Match | None:
    """Retain original identity and priority in native copies of legacy records."""
    return _LEGACY_ITEM_RE.fullmatch(re.sub(r"^[\s:-]+", "", title))


def ledger_item_match(heading: str) -> re.Match | None:
    found = LEDGER_ITEM_RE.match(heading)
    if found is not None:
        return found
    legacy = _LEGACY_ITEM_RE.fullmatch(heading)
    if legacy is None:
        return None
    alias = legacy['kind'] + '-' + legacy['raw'].replace('.', '-')
    return LEDGER_ITEM_RE.match(alias + ' - ' + heading)


def _closed_legacy_container(heading: str) -> bool:
    heading = re.sub(r"^[0-9]+[.)]\s*", "", heading.strip())
    return bool(re.fullmatch(r"Resolved(?: items)?", heading, re.IGNORECASE) or re.fullmatch(
        r"Documented-but-not-implemented items closed in v[0-9]+\.[0-9]+\.[0-9]+ \(audit trail\)",
        heading, re.IGNORECASE,
    ))


def parse_ledger_full(text: str) -> tuple[list[GapItem], list[str]]:
    """(items, problems) of a known-gaps file.

    An item is a level-3 to level-6 heading whose text starts with an id such as
    `WN-3`, `WN-D`, or `DF-v24`. It is resolved by a RESOLVED or CLOSED marker as its
    status prefix or at the heading's end, or by sitting under a `### Resolved...`
    subsection; migrated when its heading ends with ` - MIGRATED to vX.Y.Z`; open
    otherwise, wherever it sits. Headings inside fenced code are ignored.

    A problem makes the whole ledger `cannot-verify` for the minor verdict: a fence
    left open at the end, a heading or a list or table row outside any item that
    starts like an item id but is not an item, a heading outside any item that reads
    as a gap entry without an id (two entry fields in its own text, or a MIGRATED
    marker), an id shared by an unresolved item and any other item in the same patch
    section, or a header
    `**Open items**: N` that disagrees with the number of open items parsed.
    """
    lines = text.splitlines(keepends=True)
    offsets: list[int] = []
    pos = 0
    for line in lines:
        offsets.append(pos)
        pos += len(line)
    mask, unclosed = fence_mask(lines)
    problems = ["unclosed-fence"] if unclosed else []
    headings: list[tuple[int, int, str, int]] = []  # (line, level, text, text end within line)
    for index, raw in enumerate(lines):
        if mask[index]:
            continue
        lead = 1 if index == 0 and raw.startswith("\ufeff") else 0
        match = _HEADING_RE.match(raw[lead:].rstrip("\r\n"))
        if match:
            headings.append((index, len(match.group(1)), match.group(2) or "", lead + match.end(2) if match.group(2) else lead))
    items: list[GapItem] = []
    legacy_aliases: set[str] = set()
    legacy_raw_ids: set[str] = set()
    item_lines: set[int] = set()
    section = subsection = ""
    for h, (index, level, heading, text_end) in enumerate(headings):
        found = ledger_item_match(heading) if level >= 3 else None
        if found is None:
            if _ITEM_LIKE_RE.match(heading):
                problems.append(f"line {index + 1} heading")
            if level <= 2:
                section, subsection = heading, ""
            elif level == 3:
                subsection = heading
            continue
        legacy = _LEGACY_ITEM_RE.fullmatch(heading)
        if legacy is not None:
            if legacy['raw'] in legacy_raw_ids:
                problems.append('legacy-identity-ambiguous')
            legacy_raw_ids.add(legacy['raw'])
            legacy_aliases.add(found.group('id'))
        end_line = len(lines)
        for later_index, later_level, later_text, _ in headings[h + 1:]:
            if later_level <= level or (later_level >= 3 and ledger_item_match(later_text)):
                end_line = later_index
                break
        item_lines.update(range(index, end_line))
        start = offsets[index]
        body_start = offsets[index + 1] if index + 1 < len(lines) else len(text)
        end = offsets[end_line] if end_line < len(lines) else len(text)
        title = found.group("title")
        migrated = MIGRATED_RE.search(title)
        if resolved_title(title) or (not migrated and (subsection.lower().startswith("resolved")
                or legacy is not None and _closed_legacy_container(section))):
            state = "resolved"
        elif migrated:
            state = "migrated"
        else:
            state = "open"
        items.append(GapItem(
            gid=found.group("id"), kind=found.group("kind"), title=title, state=state,
            target=migrated.group("target") if migrated else None, section=section,
            subsection=subsection, level=level, start=start, heading_end=start + text_end,
            end=end, body=text[body_start:end],
        ))
    # A short id may recur across patch sections (`v0.2.0#WN-3` and `v0.2.1#WN-3` are
    # distinct items the carry tooling addresses by section); only a repeat inside one
    # section is ambiguous.
    seen: dict[tuple[str, str], int] = {}
    for item in items:
        seen[(item.section, item.gid)] = seen.get((item.section, item.gid), 0) + 1
    for gid in dict.fromkeys(
        i.gid for i in items if i.state != "resolved" and seen[(i.section, i.gid)] > 1
    ):
        problems.append(f"duplicate-id {gid}")
    for alias in sorted(legacy_aliases):
        if sum(item.gid == alias for item in items) > 1:
            problems.append('legacy-alias-collision')
    next_heading = {line: (headings[h + 1][0] if h + 1 < len(headings) else len(lines))
                    for h, (line, *_rest) in enumerate(headings)}
    section = subsection = ""
    for index, raw in enumerate(lines):
        if mask[index] or index in item_lines:
            continue
        heading = _HEADING_RE.match(raw.rstrip("\r\n"))
        if heading:
            level, title = len(heading.group(1)), heading.group(2) or ""
            if level <= 2:
                section = title
                subsection = ""
            elif level == 3:
                subsection = title
            own = range(index + 1, next_heading.get(index, index + 1))
            if level >= 3 and not _LEGACY_CLOSED_RE.fullmatch(title) and _lost_id(title, subsection, [lines[k] for k in own if not mask[k]]):
                problems.append(f"line {index + 1} heading-without-id")
            continue
        row = _ROW_RE.match(raw.rstrip("\r\n"))
        if (row and _ITEM_LIKE_RE.match(row.group("rest")) and not subsection.lower().startswith("resolved")
                and not _closed_legacy_container(section)):
            problems.append(f"line {index + 1} row")
    header = _header(text, lines, mask)
    stated = _OPEN_ITEMS_LINE_RE.search(header)
    if stated and int(stated.group(1)) != sum(1 for i in items if i.state == "open"):
        problems.append("open-items-count")
    return items, problems


def _lost_id(title: str, subsection: str, body: list[str]) -> bool:
    """A non-item heading that reads as a gap entry whose id was removed.

    Closed and Resolved-section headings never count: losing the id of resolved work
    hides nothing that is still owed.
    """
    if subsection.lower().startswith("resolved") or _CLOSURE_WORD_RE.search(title):
        return False
    if MIGRATED_RE.search(title):
        return True
    fields = {m.group("field").lower() for m in map(_GAP_FIELD_RE.match, body) if m}
    return len(fields) >= 2


def parse_ledger(text: str) -> list[GapItem]:
    return parse_ledger_full(text)[0]


def ledger_rels(major: int, minor: int) -> list[str]:
    """Every path a ledger for this minor could have, active layouts first."""
    return [pattern.format(M=major, m=minor) for pattern, _ in LEDGER_LAYOUTS]


def _layout_of(rel: str, major: int, minor: int) -> str | None:
    for pattern, layout in LEDGER_LAYOUTS:
        if pattern.format(M=major, m=minor) == rel:
            return layout
    return None


def load_ledgers(root: Path, *, max_bytes: int | None = None) -> tuple[list[Ledger], list[str]]:
    """Every known-gaps ledger at a layout path, and the paths that could not be read."""
    try:
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise OSError("not a directory")
    except OSError as exc:
        raise ObservationUnavailable("ledgers.root") from exc
    seen: dict[str, Path] = {}
    for pattern in LEDGER_GLOBS:
        for path in sorted(root.glob(pattern)):
            seen.setdefault(path.resolve().as_posix(), path)
    ledgers: list[Ledger] = []
    unreadable: list[str] = []
    for path in seen.values():
        rel = path.relative_to(root).as_posix()
        try:
            path.resolve(strict=True).relative_to(root)
        except (OSError, ValueError):
            unreadable.append(rel)
            continue
        match = _MINOR_DIR_RE.match(rel.split("/")[-2]) if "/" in rel else None
        if not match:
            continue
        minor = (int(match.group(1)), int(match.group(2)))
        layout = _layout_of(rel, *minor)
        if layout is None:
            continue  # the glob is wider than the layouts
        try:
            if max_bytes is None:
                with path.open("r", encoding="utf-8", newline="") as handle:
                    text = handle.read()
            else:
                with path.open("rb") as handle:
                    raw = handle.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    unreadable.append(rel)
                    continue
                text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            unreadable.append(rel)
            continue
        items, problems = parse_ledger_full(text)
        ledgers.append(Ledger(path, rel, minor, layout, text, items, problems))
    return sorted(ledgers, key=lambda l: (l.minor, l.layout != "active", l.rel)), unreadable


def load_ledgers_at(rctx: RepoContext, ref: str) -> tuple[list[Ledger], list[str]] | None:
    """Every ledger at a layout path as committed on `ref`, and the paths git could not show.

    None when git cannot list the ref. The minor verdict reads ledgers here, never from
    the working tree: an uncommitted or unmerged migration is not a closed gap.
    """
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-tree", "-r", "--name-only", ref, "--", "docs"])
    if rc != 0:
        return None
    ledgers: list[Ledger] = []
    unreadable: list[str] = []
    for rel in (line.strip() for line in out.splitlines()):
        parts = rel.split("/")
        if parts[-1] != "known-gaps.md" or len(parts) < 3:
            continue
        match = _MINOR_DIR_RE.match(parts[-2])
        if not match:
            continue
        minor = (int(match.group(1)), int(match.group(2)))
        layout = _layout_of(rel, *minor)
        if layout is None:
            continue
        rc, text = rctx.run([rctx.git, "-C", str(rctx.root), "show", f"{ref}:{rel}"])
        if rc != 0:
            unreadable.append(rel)
            continue
        items, problems = parse_ledger_full(text)
        ledgers.append(Ledger(rctx.root / rel, rel, minor, layout, text, items, problems))
    return sorted(ledgers, key=lambda l: (l.minor, l.layout != "active", l.rel)), unreadable


def normalize_gap_id(value: str) -> str | None:
    """`v0.5.2#WN-3` and `v0.5#WN-3` both name `v0.5#WN-3`: ids are unique per minor file."""
    match = re.match(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)(?:\.\d+)?#(" + GAP_ID + r")$", value or "")
    return f"v{match.group(1)}.{match.group(2)}#{match.group(3)}" if match else None


HISTORICAL_SCOPE = "legacy-ledger-reconciliation-v1"


def _lf_hash(text: str) -> str:
    return hashlib.sha256(text.replace('\r\n', '\n').encode('utf-8')).hexdigest()


def _historical_record_matches(item: GapItem, spec: dict) -> bool:
    title = MIGRATED_RE.sub('', item.title).removeprefix(' - ').rstrip()
    raw = _LEGACY_ITEM_RE.fullmatch(title)
    return bool(raw and item.gid == spec.get('alias') and raw['raw'] == spec.get('raw_id')
                and raw['kind'] == spec.get('kind') and raw['priority'] == str(spec.get('priority'))
                and hashlib.sha256(title.encode('utf-8')).hexdigest() == spec.get('heading_sha256')
                and _lf_hash(item.body) == spec.get('body_sha256'))


def validate_owner_record(ck: ModuleType, rctx: RepoContext, record: dict, spec: dict, *, archived: Path | None = None) -> Path:
    """One exact older authority in this repository; retirement never means completion."""
    keys = {'path', 'sha256', 'minor', 'nonce', 'members'}
    if not isinstance(spec, dict) or set(spec) != keys:
        raise ValueError('retirement record shape is invalid')
    path = Path(spec['path'])
    root = ck._runs_dir().resolve()
    if (not path.is_absolute() or path.parent != root
            or not re.fullmatch(r'[0-9a-f]{64}\.json', path.name)
            or not re.fullmatch(r'[0-9a-f]{64}', str(spec['sha256']))
            or not MINOR_RE.fullmatch(str(spec['minor'])) or minor_of(spec['minor']) >= minor_of(record['minor'])
            or not isinstance(spec['members'], list) or not spec['members']):
        raise ValueError('retirement target is not an exact older native authority')
    if ck._private_reparse(path):
        raise ValueError('retirement source is a redirected artifact')
    body_path = archived or path
    if ck._private_reparse(body_path):
        raise ValueError('retirement artifact is redirected')
    if not body_path.is_file() or body_path.stat().st_size > 1_000_000:
        raise ValueError('retirement source is not a bounded local record')
    raw = body_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec['sha256']:
        raise ValueError('older authority changed after review')
    old = json.loads(raw)
    key = ck._secret(create=False)
    if (not isinstance(old, dict) or key is None or old.get('schema') != ck.SCHEMA_MINOR
            or old.get('scope') != 'minor' or old.get('minor') != spec['minor']
            or old.get('nonce') != spec['nonce'] or old.get('repo') != record.get('repo')
            or old.get('completed') or not hmac.compare_digest(str(old.get('approvals_hmac', '')), ck._sign(old, key))
            or sorted(member['version'] for member in old['members']) != sorted(spec['members'])):
        raise ValueError('older authority does not match authenticated retirement scope')
    if archived is None:
        candidates = authority_records(ck, rctx, lambda value: isinstance(value, dict)
            and value.get('schema') == ck.SCHEMA_MINOR and value.get('nonce') == spec['nonce'])
        if path.resolve() not in {candidate.resolve() for candidate in candidates} or ck.lock_live(path):
            raise ValueError('older authority is not registered here or has a live runner')
    return path


def validate_owner_retirements(ck: ModuleType, rctx: RepoContext, record: dict, specs: object) -> None:
    if not isinstance(specs, list) or len(specs) > 4:
        raise ValueError('retirement list is unbounded')
    seen = set()
    for spec in specs:
        path = validate_owner_record(ck, rctx, record, spec)
        if path.resolve() in seen:
            raise ValueError('retirement list contains a duplicate authority')
        seen.add(path.resolve())


def historical_scope_request(ck: ModuleType, rctx: RepoContext, record: dict, request: dict) -> dict:
    """Validate the exact displayed supplemental scope before consuming an answer."""
    keys = {'kind', 'minor', 'baseline_head', 'destination', 'ids', 'named', 'manifest', 'repair', 'tooling'}
    if (not isinstance(request, dict) or set(request) not in (keys, keys | {'owner_retirements'}) or request['kind'] != HISTORICAL_SCOPE
            or request['minor'] != record.get('minor') or request['baseline_head'] != record.get('start_head')
            or request['destination'] != next_minor(str(record['minor'])) + '.0'):
        raise ValueError('historical scope differs from the frozen run')
    validate_owner_retirements(ck, rctx, record, request.get('owner_retirements', []))
    ids, named = request['ids'], request['named']
    if (not isinstance(ids, list) or not ids or len(ids) > 256 or len(set(ids)) != len(ids)
            or not all(isinstance(pid, str) and normalize_gap_id(pid) == pid for pid in ids)
            or not isinstance(named, list) or len(named) != len(set(named)) or set(named) != set(ids)):
        raise ValueError('historical scope needs exact unique individually named identities')
    if any(set(ids) & set(scope['request']['ids']) for scope in historical_supplements(record)):
        raise ValueError('historical scope overlaps existing supplemental authority')
    original = next((c for c in record.get('approvals', {}).get('classes', [])
                     if c.get('class') == 'gap-migration'), {})
    if set(ids) & set(original.get('bound', [])):
        raise ValueError('supplement may not rewrite original migration authority')
    tooling = request['tooling']
    runtime = {'scripts/check_plan_completion.py', 'scripts/completion_minor.py', 'scripts/minor_close.py'}
    if (not isinstance(tooling, dict) or set(tooling) != {'base_head', 'paths', 'max_fix_cycles'}
            or not re.fullmatch(r'[0-9a-f]{40}', str(tooling['base_head']))
            or type(tooling['max_fix_cycles']) is not int or not 1 <= tooling['max_fix_cycles'] <= 3
            or not isinstance(tooling['paths'], dict) or not runtime <= set(tooling['paths'])
            or len(tooling['paths']) > 12
            or any(not (rel in runtime or rel == 'catalog/skills/workflow/implement-phase/references/completion-contract.md'
                           or re.fullmatch(r'tests/validators/test_[a-z_]+\.py', rel))
                   or not re.fullmatch(r'[0-9a-f]{64}', str(digest)) for rel, digest in tooling['paths'].items())):
        raise ValueError('historical tooling packet is unbounded or malformed')
    for rel in runtime:
        if hashlib.sha256((Path(ck.__file__).parent / Path(rel).name).read_bytes()).hexdigest() != tooling['paths'][rel]:
            raise ValueError('native tooling differs from the reviewed packet')
    reference = request['manifest']
    if not isinstance(reference, dict) or set(reference) != {'path', 'sha256'}:
        raise ValueError('historical manifest reference is malformed')
    path = Path(reference['path'])
    requests_root = (ck._runs_dir().parent / 'requests').resolve()
    if (not path.is_absolute() or not path.is_relative_to(requests_root)
            or any(part == '..' or part.endswith(('.', ' ')) or ':' in part
                   for part in path.relative_to(requests_root).parts)):
        raise ValueError('historical manifest must be an owned local request artifact')
    component = requests_root
    for part in path.relative_to(requests_root).parts:
        component = component / part
        if ck._private_reparse(component):
            raise ValueError('historical manifest path is redirected')
    if not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError('historical manifest must be a bounded local file')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != reference['sha256']:
        raise ValueError('historical manifest changed after review')
    manifest = json.loads(raw)
    if (not isinstance(manifest, dict) or set(manifest) != {'schema', 'baseline_head', 'destination', 'ledgers', 'records'}
            or manifest['schema'] != 1 or manifest['baseline_head'] != request['baseline_head']
            or manifest['destination'] != request['destination'] or not isinstance(manifest['records'], list)
            or not isinstance(manifest['ledgers'], dict)):
        raise ValueError('historical manifest has an unsupported shape')
    ledgers, unreadable = load_ledgers(rctx.root)
    if unreadable or any(ledger.problems for ledger in ledgers):
        raise ValueError('historical inventory remains unreadable')
    current = {ledger.rel: ledger for ledger in ledgers}
    for rel, digest in manifest['ledgers'].items():
        ledger = current.get(rel)
        if ledger is None or ledger.layout != 'archive' or ledger.minor >= minor_of(str(record['minor'])):
            raise ValueError('historical manifest names an unapproved source layout')
        rc, published = rctx.run([rctx.git, '-C', str(rctx.root), 'show', request['baseline_head'] + ':' + rel])
        if rc != 0 or _lf_hash(published) != digest or _lf_hash(ledger.text) != digest:
            raise ValueError('historical ledger differs from the immutable reviewed baseline')
    seen, raw_ids = set(), set()
    for spec in manifest['records']:
        if not isinstance(spec, dict) or set(spec) != {'source', 'raw_id', 'alias', 'kind', 'priority', 'heading_sha256', 'body_sha256'}:
            raise ValueError('historical identity record is malformed')
        ledger = current.get(spec['source'])
        if ledger is None or spec['source'] not in manifest['ledgers']:
            raise ValueError('historical identity lacks its complete source ledger')
        pid = ledger.token() + '#' + str(spec['alias'])
        identity = (spec['source'], spec['raw_id'])
        matches = [item for item in ledger.items if item.gid == spec['alias']]
        state, baseline = items_at(rctx, request['baseline_head'], ledger.minor, spec['alias'])
        if (pid in seen or identity in raw_ids or len(matches) != 1 or matches[0].state != 'open'
                or not _historical_record_matches(matches[0], spec) or state != 'met'
                or len(baseline) != 1 or baseline[0].state != 'open'
                or not _historical_record_matches(baseline[0], spec)):
            raise ValueError('historical identity, body or baseline is ambiguous or changed')
        seen.add(pid)
        raw_ids.add(identity)
    if seen != set(ids):
        raise ValueError('historical manifest and reviewed identity list differ')
    expected = {ledger.token() + '#' + item.gid for ledger in ledgers
                if ledger.rel in manifest['ledgers'] for item in ledger.items
                if item.state == 'open' and legacy_title(item.title) is not None}
    if expected != seen:
        raise ValueError('historical manifest omits an open legacy source record')
    repair = request['repair']
    if not isinstance(repair, dict) or set(repair) != {'blocker', 'fingerprint', 'ids', 'probe_command'}:
        raise ValueError('historical repair binding is malformed')
    index = repair['blocker']
    if type(index) is not int or not 0 <= index < len(record.get('blockers', [])):
        raise ValueError('historical repair names no existing blocker')
    blocker = record['blockers'][index]
    if (not blocker.get('open') or blocker.get('category') != 'platform-unavailable'
            or approval_binding.blocker_fingerprint(blocker) != repair['fingerprint']
            or (blocker.get('request') or {}).get('verification')):
        raise ValueError('historical repair condition changed or already has a probe')
    repair_ids = repair['ids']
    if (not isinstance(repair_ids, list) or len(repair_ids) != len(set(repair_ids))
            or not set(ids) <= set(repair_ids)
            or not set(repair_ids) - set(ids) <= set(original.get('bound', []))):
        raise ValueError('corrective migration adds unreviewed identities')
    member = blocker.get('version')
    expected_command = [sys.executable, str(Path(ck.__file__).resolve()), 'probe-condition', '--minor', str(record['minor']),
                        '--member', str(member), '--repo', str(rctx.root), '--session', str(record['session_id']),
                        '--blocker', str(index)]
    if repair['probe_command'] != expected_command:
        raise ValueError('repair probe is not the exact native read-only command')
    return {'request': json.loads(json.dumps(request)), 'manifest': manifest, 'manifest_bytes_sha256': hashlib.sha256(raw).hexdigest()}


def historical_supplements(record: dict | None) -> list[dict]:
    result = []
    scopes = ((record or {}).get('approvals') or {}).get('supplemental_gap_migrations', [])
    if not isinstance(scopes, list):
        return result
    for scope in scopes:
        try:
            request, capture = scope['request'], scope['capture']
            if (scope['run_nonce'] == (record or {}).get('nonce') and capture['origin'] == 'native-answer'
                    and all(re.fullmatch(r'[0-9a-f]{64}', str(capture[key])) for key in ('page_sha256', 'prompt_sha256'))
                    and request['kind'] == HISTORICAL_SCOPE and request['minor'] == (record or {}).get('minor')
                    and request['baseline_head'] == (record or {}).get('minor_start_head', (record or {}).get('start_head'))
                    and scope['scope_id'] == hashlib.sha256(approval_binding.canonical(request)).hexdigest()
                    and isinstance(request['ids'], list) and set(request['ids']) == set(request['named'])
                    and request['manifest']['sha256'] == scope['manifest_bytes_sha256']
                    and isinstance(scope['manifest']['records'], list)):
                result.append(scope)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return result


def historical_scope(record: dict | None, pid: str, scope_id: str | None = None) -> dict | None:
    matches = [scope for scope in historical_supplements(record)
               if pid in scope['request']['repair']['ids'] and (scope_id is None or scope['scope_id'] == scope_id)]
    return matches[0] if len(matches) == 1 else None


def historical_source_status(rctx: RepoContext, record: dict, pid: str, current: GapItem | None) -> str:
    scope = historical_scope(record, pid)
    if scope is None or pid not in scope['request']['ids']:
        return 'unmet'
    specs = [entry for entry in scope['manifest']['records']
             if entry['alias'] == pid.split('#')[1]
             and Path(entry['source']).parent.name == pid.split('#')[0]]
    if len(specs) != 1 or current is None or not _historical_record_matches(current, specs[0]):
        return 'unmet'
    source_minor = minor_of(pid.split('#')[0])
    state, originals = items_at(rctx, scope['request']['baseline_head'], source_minor, current.gid)
    if state != 'met':
        return state
    return 'met' if len(originals) == 1 and originals[0].state == 'open' and _historical_record_matches(originals[0], specs[0]) else 'unmet'


def repair_scope_record(ck: ModuleType, rctx: RepoContext, token: str, session: str, scope_id: str | None = None) -> tuple[dict, dict, dict]:
    """Authenticate one signed corrective scope without waiving its sole technical blocker."""
    state = load_minor(ck, rctx, token, session)
    record = state.record
    if (record is None or record.get('pause') or record.get('completed')
            or not session or record.get('session_id') != session):
        raise ValueError('corrective scope has no active authenticated owner')
    scopes = [scope for scope in historical_supplements(record) if scope_id is None or scope['scope_id'] == scope_id]
    if len(scopes) != 1:
        raise ValueError('corrective scope is missing or ambiguous')
    scope = scopes[0]
    repair = scope['request']['repair']
    opens = [(index, entry) for index, entry in enumerate(record.get('blockers', [])) if entry.get('open')]
    if len(opens) != 1 or opens[0][0] != repair['blocker']:
        raise ValueError('corrective scope requires only its named technical blocker')
    index, entry = opens[0]
    expected = repair['fingerprint']
    bindings = record.get('approvals', {}).get('condition_probe_bindings', [])
    bound = [binding for binding in bindings if binding.get('scope_id') == scope['scope_id']]
    if bound:
        if len(bound) != 1 or bound[0]['old_fingerprint'] != expected or bound[0]['blocker'] != index:
            raise ValueError('corrective probe history is ambiguous')
        expected = bound[0]['new_fingerprint']
        if entry.get('at') != bound[0]['at']:
            raise ValueError('corrective probe freshness anchor changed')
        if entry.get('request', {}).get('verification', {}).get('command') != repair['probe_command']:
            raise ValueError('corrective probe command changed')
    if (entry.get('category') != 'platform-unavailable' or approval_binding.blocker_fingerprint(entry) != expected
            or state.forced != (f"BLOCKED: platform-unavailable ({entry.get('version')})", ck.EXIT_BLOCKED)
            or _owned_member(ck, rctx, record, record_file(ck, rctx, token))):
        raise ValueError('corrective owner or technical condition changed')
    return record, scope, entry


def repair_command(function):
    @wraps(function)
    def wrapped(ck, args):
        try:
            return function(ck, args)
        except (ValueError, OSError, KeyError, TypeError, StopIteration):
            return ck._blocked('condition-probe-unverified')
    return wrapped


@repair_command

def cmd_probe_condition(ck: ModuleType, args: argparse.Namespace) -> int:
    """Read-only proof of the bound technical condition, retaining ordinary member checks."""
    rctx = minor_context(ck, args.repo)
    record, scope, entry = repair_scope_record(ck, rctx, args.minor, args.session)
    repair = scope['request']['repair']
    if args.blocker != repair['blocker'] or args.member != entry.get('version'):
        raise ValueError('probe differs from its exact bound condition')
    member = next(member for member in record['members'] if member['version'] == args.member)
    plan = next(plan for plan in scan_plans(rctx.root, *parse_minor(ck, args.minor)) if plan.version == args.member)
    notices = []
    result = evaluate_member(ck, rctx, record, member, plan, notices)
    lines = [(name, status) for name, status in result.lines if not name.startswith('cleanup.')]
    gaps, details = gaps_minor_status(ck, rctx, args.minor, record)
    lines.append(('gaps.minor', gaps))
    for name, status in lines:
        print(f'{name} {status}')
    for notice in notices + details:
        print(f'notice: {notice}', file=sys.stderr)
    return 0 if lines and all(status in _MET for _, status in lines) and rctx.budget.remaining() > 0 else 1


@minor_writer
@repair_command
def cmd_record_bind_probe(ck: ModuleType, args: argparse.Namespace) -> int:
    """Attach one reviewed literal probe, preserving the original blocker and a failed real observation."""
    rctx = minor_context(ck, args.repo)
    record, scope, entry = repair_scope_record(ck, rctx, args.minor, args.session, args.repair_scope)
    repair = scope['request']['repair']
    if args.blocker != repair['blocker'] or args.member != entry.get('version'):
        raise ValueError('probe binding differs from its reviewed member')
    if entry.get('request', {}).get('verification'):
        raise ValueError('probe is already bound')
    rc, output = rctx.run(repair['probe_command'])
    if rc != 1 or not output.strip():
        raise ValueError('probe binding requires a real incomplete-condition observation')
    old = json.loads(json.dumps(entry))
    bound_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec='microseconds')
    entry['at'] = bound_at
    entry['request'] = {**entry.get('request', {}), 'verification': {'command': repair['probe_command']}}
    binding = {'scope_id': scope['scope_id'], 'blocker': args.blocker, 'original': old,
               'old_fingerprint': repair['fingerprint'], 'new_fingerprint': approval_binding.blocker_fingerprint(entry),
               'at': bound_at, 'command': repair['probe_command'], 'exit_code': rc,
               'output': output, 'output_sha256': hashlib.sha256(output.encode('utf-8')).hexdigest()}
    record['approvals'].setdefault('condition_probe_bindings', []).append(binding)
    record['approvals_hmac'] = ck._sign(record, ck._secret(create=False) or b'')
    ck._write_record(record_file(ck, rctx, args.minor), record)
    print(f'BOUND probe blocker {args.blocker}; condition remains open')
    return 0


def _retirement_committed(ck: ModuleType, path: Path, nonce: str, intent: dict) -> bool | None:
    """Read durable signed state, never infer the commit point from mutated memory."""
    try:
        current = json.loads(path.read_bytes())
        key = ck._secret(create=False)
        if (key is None or current.get('nonce') != nonce
                or not hmac.compare_digest(str(current.get('approvals_hmac', '')), ck._sign(current, key))):
            return None
        receipts = current.get('approvals', {}).get('owner_retirement_receipts', [])
        if not isinstance(receipts, list):
            return None
        return any(isinstance(proof, dict) and all(proof.get(key) == value for key, value in intent.items())
                   for proof in receipts)
    except (OSError, ValueError, TypeError, AttributeError):
        return None


@repair_command
def cmd_record_retire_owner(ck: ModuleType, args: argparse.Namespace) -> int:
    """Retire only the exact separately approved older control record; preserve all bytes."""
    rctx = minor_context(ck, args.repo)
    record, _scope, _entry = repair_scope_record(ck, rctx, args.minor, args.session, args.repair_scope)
    attempted = False
    old_path = retired = receipt = intent = None
    try:
        with ck.minor_transaction(record):
            record, scope, _entry = repair_scope_record(ck, rctx, args.minor, args.session, args.repair_scope)
            specs = [spec for spec in scope['request'].get('owner_retirements', []) if spec['path'] == args.record]
            if len(specs) != 1:
                raise ValueError('older record is outside the exact retirement grant')
            spec = specs[0]
            old_path = Path(spec['path'])
            directory = ck._runs_dir().resolve() / 'retired'
            retired = directory / (old_path.stem + '.' + scope['scope_id'] + '.json')
            if (ck._private_reparse(directory)
                    or directory.resolve() != directory or ck._private_reparse(retired)):
                raise ValueError('retirement destination is unsafe')
            intent = {**spec, 'retired_path': str(retired), 'scope_id': scope['scope_id'],
                      'outcome': 'retired-unfinished; original tasks and record bytes preserved'}
            existing = [proof for proof in record['approvals'].get('owner_retirement_receipts', [])
                        if proof.get('scope_id') == scope['scope_id'] and proof.get('path') == spec['path']]
            with ck._minor_os_lock(old_path.with_name(old_path.stem + '.mutation.lock'), rctx.budget):
                if existing:
                    if len(existing) != 1 or old_path.exists() or any(existing[0].get(key) != value for key, value in intent.items()):
                        raise ValueError('retirement replay or receipt conflict')
                    validate_owner_record(ck, rctx, record, spec, archived=retired)
                    print(f'ALREADY RETIRED owner {spec["minor"]}')
                    return 0
                if retired.exists():
                    if old_path.exists():
                        raise ValueError('retirement destination and original both exist')
                    validate_owner_record(ck, rctx, record, spec, archived=retired)
                else:
                    validate_owner_record(ck, rctx, record, spec)
                    attempted = True
                    ck._retire(old_path, destination=retired)
                    validate_owner_record(ck, rctx, record, spec, archived=retired)
                receipt = {**intent, 'at': ck._now()}
                record['approvals'].setdefault('owner_retirement_receipts', []).append(receipt)
                record['approvals_hmac'] = ck._sign(record, ck._secret(create=False) or b'')
                ck._write_record(record_file(ck, rctx, args.minor), record)
        print(f'RETIRED owner {spec["minor"]}; unfinished work preserved')
        return 0
    except BaseException:
        if attempted and retired is not None:
            # Reacquire in the same descending order before classifying durable state.
            # Recovery and old-slot creation use these exact native locks too.
            current_lock = record.record_path.with_name(record.record_path.stem + '.mutation.lock')
            old_lock = old_path.with_name(old_path.stem + '.mutation.lock')
            with ck._minor_os_lock(current_lock, rctx.budget):
                with ck._minor_os_lock(old_lock, rctx.budget):
                    if retired.exists():
                        committed = _retirement_committed(ck, record.record_path, record['nonce'], intent)
                        if committed is False:
                            if old_path.exists() or hashlib.sha256(retired.read_bytes()).hexdigest() != spec['sha256']:
                                raise ck.MinorConflict('owner-retirement-rollback-conflict') from None
                            try:
                                os.link(retired, old_path)  # Exclusive creation never overwrites a recreated slot.
                                retired.unlink()
                            except OSError as exc:
                                raise ck.MinorConflict('owner-retirement-rollback-conflict') from exc
                        elif committed is None:
                            raise ck.MinorConflict('owner-retirement-commit-uncertain; archive preserved') from None
        raise


def migration_class(record: dict | None) -> tuple[set[str], set[str]]:
    """(approved migratable ids, individually named ids), including exact signed supplements.

    Works on a schema-2 record and on its per-member projection alike.
    """
    classes = ((record or {}).get("approvals") or {}).get("classes") or []
    entry = next((c for c in classes if isinstance(c, dict) and c.get("class") == "gap-migration"), None)
    if entry is None:
        entry = {}
    bound = {normalize_gap_id(str(i)) for i in entry.get("bound") or []} - {None}
    named = {normalize_gap_id(str(i)) for i in entry.get("named") or []} - {None}
    for scope in historical_supplements(record):
        bound.update(scope['request']['ids'])
        named.update(scope['request']['named'])
    for grant in amendment_gap_grants(record):
        bound.add(grant["id"])
        if grant["named"]:
            named.add(grant["id"])
    # Native record loading authenticates the singleton; migration_gate rechecks its proof.
    entry = (record or {}).get(T027_FIELD)
    if isinstance(entry, dict) and entry.get("format") == 1 and isinstance(entry.get("page"), dict):
        pid = (entry["page"].get("gap") or {}).get("id")
        if isinstance(pid, str) and re.fullmatch(r"v4\.15#DF-[1-9]\d*", pid):
            bound.add(pid)
    return bound, named & bound


def amendment_gap_grants(record: dict | None) -> list[dict]:
    """Only authenticated amendments supply a new exact reason and baseline for new gap IDs."""
    if not record:
        return []
    if record.get("scope") == "member":
        return record.get("amendment_gap_grants", [])
    if not any(name in record for name in ("minor_amendment_format", "minor_amendments", "minor_amendment_members")):
        return []
    _all_members(record)
    return [{**item, "baseline": entry["page"]["integration_head"],
             "named": item["id"] in entry["page"]["gap_migration"]["named_high_risk_ids"]}
            for entry in record["minor_amendments"] for item in entry["page"]["gap_migration"]["items"]]


def minor_of(version: str) -> tuple[int, int]:
    parts = version.lstrip("v").split(".")
    return int(parts[0]), int(parts[1])


def next_minor(token: str) -> str:
    major, minor = minor_of(token)
    return f"v{major}.{minor + 1}"


def migration_copy_status(
    ledgers: list[Ledger], target: str, source: Ledger, item: GapItem, *,
    label: str | None = None, allow_carried: bool = False, require_reason: bool = False,
    proof_cache: dict[str, tuple[str, ...]] | None = None,
) -> tuple[str, tuple[Ledger, GapItem] | None]:
    """Prove one destination retains the source's title and complete reconciled body.

    Write preflight requires the target .0 section. Read-only verification also
    permits a later patch carrying the explicit .0 origin. Archive comparisons
    repair only moves proved by a unique archived ledger with no active peer.
    """
    # Import lazily: the write helper already imports this read-only module.
    from minor_close import (
        _TITLE_VERSION_RE,
        rewrite_links,
        rewrite_mentions,
    )

    def proof_lines(body: str) -> list[str]:
        if proof_cache is not None and body in proof_cache:
            return list(proof_cache[body])
        lines = body.splitlines(keepends=True)
        mask, _ = fence_mask(lines)
        clean_lines = [re.sub(r"\S", " ", line) if mask[index] else line for index, line in enumerate(lines)]
        code_spans = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)
        start = 0
        for end in range(len(lines) + 1):
            if end == len(lines) or mask[end] or not lines[end].strip():
                paragraph = "".join(lines[start:end])
                clean_lines[start:end] = code_spans.sub(
                    lambda match: re.sub(r"\S", " ", match.group(0)), paragraph,
                ).splitlines(keepends=True)
                start = end + 1
        in_comment = False
        visible = []
        for index, line in enumerate(lines):
            was_in_comment = in_comment
            clean = clean_lines[index]
            comments = [] if mask[index] else list(re.finditer(r"<!--|--!?>", clean))
            for comment in comments:
                in_comment = comment.group(0) == "<!--"
            visible.append("" if mask[index] or was_in_comment or in_comment or comments else clean)
        if proof_cache is not None:
            proof_cache[body] = tuple(visible)
        return visible

    def origin_label(match: re.Match) -> str | None:
        if label is None:
            return f"{match.group('minor')}#{match.group('id')}"
        qualified = PLAN_MIGRATED_FROM_RE.search(match.group(0))
        return f"{qualified.group('version')}#{qualified.group('id')}" if qualified else None

    targets = [ledger for ledger in ledgers if ledger.minor == minor_of(target)]
    matches: list[tuple[Ledger, GapItem]] = []
    reasons: list[str | None] = []
    hidden_provenance = False
    hidden_destination = False
    for ledger in targets:
        ledger_lines = ledger.text.splitlines(keepends=True)
        ledger_visible = proof_lines(ledger.text)
        ledger_fences, _ = fence_mask(ledger_lines)
        section_visible = True
        item_visible = []
        line_indices = {}
        offset = 0
        for index, line in enumerate(ledger_lines):
            line_indices[offset] = index
            offset += len(line)
            heading = _HEADING_RE.match(line.rstrip("\r\n")) if not ledger_fences[index] else None
            if heading and len(heading.group(1)) == 2:
                section_visible = bool(ledger_visible[index].strip())
            item_visible.append(section_visible and bool(ledger_visible[index].strip()))
        for copy in ledger.items:
            # Every authoritative per-line match must contain this literal id.
            # A whole-body regex can consume a second claim across newlines.
            if item.gid not in copy.body:
                continue
            lines = copy.body.splitlines(keepends=True)
            visible = proof_lines(copy.body)
            origins = []
            for index, line in enumerate(lines):
                for match in MIGRATED_FROM_RE.finditer(line):
                    origin = origin_label(match)
                    if origin == (label or f"{source.token()}#{item.gid}"):
                        proof = next((candidate for candidate in MIGRATED_FROM_RE.finditer(visible[index])
                                      if origin_label(candidate) == origin), None)
                        origins.append(proof or match)
                        hidden_provenance = hidden_provenance or proof is None
            if origins:
                matches.append((ledger, copy))
                hidden_destination = hidden_destination or not item_visible[line_indices[copy.start]]
                for origin in origins:
                    reason = MIGRATION_REASON_RE.search(origin.group("rest"))
                    reasons.append(reason.group("reason") if reason else None)
    found = matches[0] if matches else None
    if len(targets) > 1 or len(matches) > 1 or len(reasons) > 1:
        return "migration-target-ambiguous", found
    if found is None:
        return "migration-target-missing", None
    destination, copy = found
    if destination.problems:
        return "migration-target-malformed", found
    if hidden_destination:
        return "migration-target-hidden", found
    if hidden_provenance:
        return "migration-provenance-hidden", found
    if require_reason and reasons[0] not in MIGRATION_REASONS:
        return "migration-reason-invalid", found
    version = section_version(copy.section)
    lineage = [match for match in CARRIED_FROM_RE.finditer("".join(proof_lines(copy.body)))
               if match.group("version") == target]
    carried_id = LEDGER_ITEM_RE.match(lineage[0].group("id") or "") if len(lineage) == 1 else None
    carried = (
        allow_carried and version is not None and minor_of(version) == destination.minor
        and version_order(version) > version_order(target)
        and carried_id is not None and carried_id.group("kind") == copy.kind
    )
    if version != target and not carried:
        return "migration-target-wrong-section", found

    moves: list[tuple[str, str]] = []
    for archived in ledgers:
        if archived.layout != "archive" or any(
            other.minor == archived.minor and other is not archived for other in ledgers
        ):
            continue
        directory = archived.rel.rsplit("/", 1)[0]
        moves.extend((tree.format(M=archived.minor[0], m=archived.minor[1]), directory)
                     for tree in ACTIVE_TREES)

    def moved(path: str) -> str:
        for old, new in moves:
            if path == old or path.startswith(old + "/"):
                return new + path[len(old):]
        return path

    def repaired(body: str, old_dir: str) -> str:
        body, _ = rewrite_links(body, old_dir, destination.rel.rsplit("/", 1)[0], moved)
        for old, new in moves:
            # Every native mention match contains one of these literal prefixes.
            if old in body or old.replace("/", "\\") in body:
                body, _ = rewrite_mentions(body, old, new, markdown=True)
        return body.replace("\r\n", "\n").strip("\n").rstrip()

    required = repaired(item.body, source.rel.rsplit("/", 1)[0])
    actual = repaired(copy.body, destination.rel.rsplit("/", 1)[0])

    def starts_block(text: str) -> bool:
        return not required or (
            text.startswith(required)
            and (len(text) == len(required) or text[len(required)] == "\n")
        )

    def title(text: str) -> str:
        return _RESOLVED_PREFIX_RE.sub(
            "", _RESOLVED_END_RE.sub("", MIGRATED_RE.sub("", text))
        ).rstrip()

    source_title = title(item.title)
    expected_title = _TITLE_VERSION_RE.sub(
        lambda match: f"{match.group(1)}({version})", source_title, count=1
    ) if carried else source_title
    if expected_title.strip() == title(copy.title).strip():
        return ("migration-copy-complete" if starts_block(actual) else "migration-body-not-preserved"), found
    original_heading = item.gid + source_title
    lines = actual.splitlines(keepends=True)
    visible = proof_lines(actual)
    saw_title = False
    for index, line in enumerate(lines):
        heading = _HEADING_RE.match(line.rstrip("\n"))
        callout = re.match(r"^\s*(?:-\s+)?\*\*Original source\*\*:\s*(.*?)\s*$", line)
        text = heading.group(2) if heading else "Original source: " + callout.group(1) if callout else ""
        if visible[index] and (
            title(text) == "Original source: " + original_heading
        ):
            saw_title = True
            if starts_block("".join(lines[index + 1:]).lstrip("\n")):
                return "migration-copy-complete", found
    return ("migration-body-not-preserved" if saw_title else "migration-title-not-preserved"), found


def _ledger_blob(rctx: RepoContext, commit: str, rel: str, *, no_replace: bool = False) -> tuple[str, str]:
    """Reuse only successful immutable blob reads within this evaluation context."""
    key = (commit.lower(), rel) if re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", commit) else None
    if key is not None and no_replace:
        key = (*key, "no-replace")
    git = [rctx.git, *(["--no-replace-objects"] if no_replace else [])]
    cache = getattr(rctx, "_minor_blob_cache", None)
    if cache is None:
        cache = rctx._minor_blob_cache = {}
    if key is not None and key in cache:
        return "met", cache[key]
    rc, _ = rctx.run([*git, "-C", str(rctx.root), "cat-file", "-e", f"{commit}:{rel}"])
    if rc == -1:
        return "cannot-verify", ""
    if rc != 0:
        return "unmet", ""
    rc, out = rctx.run([*git, "-C", str(rctx.root), "show", f"{commit}:{rel}"])
    if rc != 0:
        return "cannot-verify", ""
    if key is not None:
        cache[key] = out
    return "met", out


def committed_ledger(rctx: RepoContext, commit: str, rel: str) -> tuple[str, list[GapItem]]:
    """Within-check snapshots of immutable history, never live refs or failed reads."""
    if rctx.budget.remaining() <= 0:
        return "cannot-verify", []
    immutable = re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit) is not None
    key = (str(rctx.root), commit, rel)
    cached = rctx.committed_ledgers.get(key) if immutable else None
    if cached is not None:
        state, items = cached
        return state, [replace(item) for item in items]
    command = [rctx.git, "-C", str(rctx.root)]
    rc, _ = rctx.run(command + ["cat-file", "-e", f"{commit}:{rel}"])
    if rc == -1:
        return "cannot-verify", []
    if rc != 0:
        # A failed lookup alone cannot distinguish absence from unreadable history.
        rc, _ = rctx.run(command + ["cat-file", "-e", f"{commit}^{{commit}}"])
        if rc != 0:
            return "cannot-verify", []
        rc, out = rctx.run(command + ["ls-tree", "--name-only", commit, "--", rel])
        if rc != 0 or out.strip():
            return "cannot-verify", []
        state, items = "unmet", []
    else:
        rc, out = rctx.run(command + ["show", f"{commit}:{rel}"])
        if rc != 0:
            return "cannot-verify", []
        items, problems = parse_ledger_full(out)
        if problems:
            return "cannot-verify", []
        state = "met"
    if immutable:
        rctx.committed_ledgers[key] = (state, tuple(replace(item) for item in items))
    return state, items


def existed_at(rctx: RepoContext, commit: str, minor: tuple[int, int], gid: str) -> str:
    """`met` when the minor's ledger at `commit` already held item `gid`, else `unmet`.

    Every layout path is tried, so a ledger archived since `commit` still resolves.
    `cannot-verify` when git cannot answer or the history is unreadable.
    """
    return items_at(rctx, commit, minor, gid)[0]


def items_at(rctx: RepoContext, commit: str, minor: tuple[int, int], gid: str) -> tuple[str, list[GapItem]]:
    """("met", the items with id `gid`) in the minor's ledger as committed at `commit`.

    Ledger text is reused through `_ledger_blob` (successful full-SHA reads only), and
    every call parses afresh, so callers never share mutable items. A ledger that does
    not parse cleanly, a spent budget, and a missing blob at a commit that does not
    exist are `cannot-verify`: an unknown commit never proves absence. `unmet` means
    the commit exists and no layout held the id.
    """
    budget = getattr(rctx, "budget", None)
    if budget is not None and budget.remaining() <= 0:
        return "cannot-verify", []
    any_blob = False
    for rel in ledger_rels(*minor):
        status, out = _ledger_blob(rctx, commit, rel)
        if status == "cannot-verify":
            return status, []
        if status != "met":
            continue
        any_blob = True
        items, problems = parse_ledger_full(out)
        if problems:
            return "cannot-verify", []
        found = [item for item in items if item.gid == gid]
        if found:
            return "met", found
    if not any_blob:
        rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "cat-file", "-e", f"{commit}^{{commit}}"])
        if rc != 0:
            return "cannot-verify", []
    return "unmet", []


def planned_followon_entry(ck: ModuleType, plan: Plan, task_id: str, frozen: str) -> tuple[str, str] | None:
    """Canonical recording-only opportunity from one exact frozen numbered task."""
    if ck.plan_hash_text(plan.text) != frozen:
        return None
    lines = plan.text.splitlines(keepends=True)
    mask, unclosed = fence_mask(lines)
    if unclosed:
        return None
    text = ''.join('\n' if mask[i] else line for i, line in enumerate(lines))
    all_tasks = list(re.finditer(r'^- \[[ xX]\] (T\d{3,}) (.+)$', text, re.MULTILINE))
    if sum(m[1] == task_id for m in all_tasks) != 1:
        return None
    for phase in re.finditer(r'^## Phase (\d+):[^\n]*\n(.*?)(?=^## |\Z)', text, re.MULTILINE | re.DOTALL):
        block = phase[2]
        tasks = list(re.finditer(r'^- \[[ xX]\] (T\d{3,}) (.+)$', block, re.MULTILINE))
        sections = list(re.finditer(r'^#### (\d+)\.(\d+) --[^\n]*\n(.*?)(?=^#### |^- \[[ xX]\] T\d|\Z)', block, re.MULTILINE | re.DOTALL))
        if len(tasks) != len(sections) or not tasks:
            continue
        if any(s[1] != phase[1] or int(s[2]) != n + 1 for n, s in enumerate(sections)):
            continue
        for index, task in enumerate(tasks):
            if task[1] != task_id:
                continue
            scope = re.fullmatch(r'File (.+) as a known gap (docs/\S+/known-gaps\.md)', task[2])
            prompts = re.findall(r'^> (.+)$', sections[index][3], re.MULTILINE)
            if scope is None or len(prompts) != 1:
                return None
            if scope[2] not in ledger_rels(*minor_of(plan.version)):
                return None
            prompt = prompts[0]
            fields = re.search(r'Reason: (.+?); Suggested next step: (.+?)\. Acceptance:', prompt)
            reference = re.search(r'Plan reference \x60([^\x60]+)\x60', prompt)
            if fields is None or reference is None or reference[1] != Path(plan.rel).name:
                return None
            title = ': Planned follow-on: ' + scope[1]
            task_hash = hashlib.sha256((task_id + ' ' + task[2]).encode('utf-8')).hexdigest()
            body = '\n\n'.join([
                '**Disposition**: planned-follow-on (OPEN)',
                f'**Source phase**: {plan.version} Phase {phase[1]} {task_id}',
                f'**Plan reference**: {Path(plan.rel).name}',
                f'**Frozen plan sha256**: {frozen}',
                f'**Frozen task sha256**: {task_hash}',
                f'**Reason**: {fields[1]}',
                f'**Suggested next step**: {fields[2]}.',
            ])
            return title, body
    return None


# A frozen task that records known gaps without the `File <scope> as a known gap` template:
# its line names this minor's ledger and says it records a gap, its line reconciles known gaps
# including a parked item, or its own sub-task prompt says "record a known gap" or "add one
# entry per/for each". The plan cannot supply the reason, so each entry binds every other field
# exactly, names a scope the frozen plan states verbatim, and carries its reason and next step
# as single lines.
RECORDED_TASK_RE = re.compile(r"\b(?:record|file|make)\b.*\bknown[- ]gap\b", re.IGNORECASE)
RECORDED_PARKED_RE = re.compile(r"\breconcile known gaps\b.*\bparked\b", re.IGNORECASE)
RECORDED_PROMPT_RE = re.compile(r"\brecord an? known gap\b|\badd one entry (?:per|for each)\b", re.IGNORECASE)
RECORDED_TITLE_RE = re.compile(r": Planned follow-on: (?P<scope>\S[^\n]{7,})")
RECORDED_BODY_RE = re.compile(
    r"\*\*Disposition\*\*: planned-follow-on \(OPEN\)\n\n"
    r"\*\*Source phase\*\*: (?P<version>v\d+\.\d+\.\d+) Phase (?P<phase>\d+) (?P<task>T\d{3,})\n\n"
    r"\*\*Plan reference\*\*: (?P<plan>[^\n]+)\n\n"
    r"\*\*Frozen plan sha256\*\*: (?P<frozen>[0-9a-f]{64})\n\n"
    r"\*\*Frozen task sha256\*\*: (?P<task_hash>[0-9a-f]{64})\n\n"
    r"\*\*Reason\*\*: [^\n]*\S[^\n]*\n\n"
    r"\*\*Suggested next step\*\*: [^\n]*\S[^\n]*\."
)


def recorded_followon_task(ck: ModuleType, plan: Plan, task_id: str, frozen: str) -> tuple[str, str] | None:
    """(phase number, task sha256) when one exact frozen task records a known gap in its minor's ledger.

    A task the exact template derives keeps its derived reason and next step, so it never qualifies here.
    """
    if ck.plan_hash_text(plan.text) != frozen or planned_followon_entry(ck, plan, task_id, frozen) is not None:
        return None
    lines = plan.text.splitlines(keepends=True)
    mask, unclosed = fence_mask(lines)
    if unclosed:
        return None
    text = ''.join('\n' if mask[i] else line for i, line in enumerate(lines))
    tasks = [m for m in re.finditer(r'^- \[[ xX]\] (T\d{3,}) (.+)$', text, re.MULTILINE) if m[1] == task_id]
    if len(tasks) != 1:
        return None
    task = tasks[0]
    phases = [p for p in re.finditer(r'^## Phase (\d+):[^\n]*\n', text, re.MULTILINE) if p.end() <= task.start()]
    if not phases:
        return None
    phase = phases[-1]
    if re.search(r'^## ', text[phase.end():task.start()], re.MULTILINE):
        return None
    sections = [s for s in re.finditer(r'^#### \d+\.\d+ -{1,2} [^\n]*\n', text, re.MULTILINE)
                if phase.end() <= s.start() < task.start()]
    prompt = ' '.join(re.findall(r'^> (.+)$', text[sections[-1].end():task.start()], re.MULTILINE)) if sections else ''
    names_ledger = (task[2].rsplit(' ', 1)[-1] in ledger_rels(*minor_of(plan.version))
                    and RECORDED_TASK_RE.search(task[2]) is not None)
    if not (names_ledger or RECORDED_PARKED_RE.search(task[2]) or RECORDED_PROMPT_RE.search(prompt)):
        return None
    return phase[1], hashlib.sha256((task_id + ' ' + task[2]).encode('utf-8')).hexdigest()


def recorded_followon(ck: ModuleType, rctx: RepoContext, plan: Plan, frozen: str,
                      source_minor: tuple[int, int], title: str, body: str) -> bool:
    """A bound entry whose scope the frozen plan names; a second entry with the same task and title is refused."""
    found = RECORDED_BODY_RE.fullmatch(body)
    titled = RECORDED_TITLE_RE.fullmatch(title)
    if found is None or titled is None or titled['scope'] not in plan.text.replace('\r\n', '\n'):
        return False
    if found['version'] != plan.version or found['plan'] != Path(plan.rel).name or found['frozen'] != frozen:
        return False
    if recorded_followon_task(ck, plan, found['task'], frozen) != (found['phase'], found['task_hash']):
        return False
    ledgers, unreadable = load_ledgers(rctx.root)
    if unreadable:
        return False
    line = f"**Source phase**: {plan.version} Phase {found['phase']} {found['task']}"
    citing = [i for ledger in ledgers if ledger.minor == source_minor for i in ledger.items
              if line in i.body.replace('\r\n', '\n').splitlines() and MIGRATED_RE.sub('', i.title).rstrip() == title]
    return len(citing) == 1


def planned_followon(rctx: RepoContext, record: dict | None, source_minor: tuple[int, int], item: GapItem | None) -> bool:
    """Recording-task disposition; callers already loaded a verified schema-2 record.

    No approval, migration bound, budget or record is changed. Free-form additions
    are defects, not the exact predeclared opportunity, and fail closed.
    """
    if not record or record.get('schema') != 2 or record.get('scope') not in {'minor', 'member'}:
        return False
    if item is None or item.kind != 'DF' or item.sensitive() or item.state not in {'open', 'migrated'}:
        return False
    if source_minor != minor_of(str(record.get('minor') or 'v0.0')):
        return False
    body = item.body.replace('\r\n', '\n').strip()
    source = re.search(r'^\*\*Source phase\*\*: (v\d+\.\d+\.\d+) Phase \d+ (T\d{3,})$', body, re.MULTILINE)
    if source is None or section_version(item.section) != source[1]:
        return False
    if record.get('scope') == 'minor':
        members = [m for m in _all_members(record) if m.get('version') == source[1]]
    else:
        members = [record] if record.get('version') == source[1] else []
    if len(members) != 1:
        return False
    import check_plan_completion as ck
    try:
        plans = [p for p in scan_plans(rctx.root, *source_minor) if p.version == source[1]]
    except (MinorMalformed, OSError, ValueError):
        return False
    if len(plans) != 1:
        return False
    member, plan = members[0], plans[0]
    if not member_identity_ok(ck, member, plan):
        return False
    expected = planned_followon_entry(ck, plan, source[2], str(member['plan_sha256']))
    title = MIGRATED_RE.sub('', item.title).rstrip()
    if expected == (title, body) or recorded_followon(ck, rctx, plan, str(member['plan_sha256']), source_minor, title, body):
        return True
    original = archived_followon_plan(rctx, record, member, plan, ck)
    if original is None:
        return False
    frozen = ck.plan_hash_text(original.text)
    expected = planned_followon_entry(ck, original, source[2], frozen)
    return expected == (title, body) or recorded_followon(ck, rctx, original, frozen, source_minor, title, body)


def archived_followon_plan(rctx: RepoContext, record: dict, member: dict, plan: Plan, ck: ModuleType) -> Plan | None:
    """Recover only the signed publication-start plan behind an actual archive repair."""
    archived = member.get('archived')
    if archived is not None:
        return _signed_original_plan(rctx, record, member, plan, ck)
    major, minor = minor_of(plan.version)
    archive = ARCHIVE_TREE.format(M=major, m=minor)
    name = Path(plan.rel).name
    if plan.rel != f'{archive}/plans/{name}' or member.get('plan_path') != plan.rel:
        return None
    if not any(c.get('class') == 'archive-minor' for c in record.get('approvals', {}).get('classes', [])):
        return None
    active = [t.format(M=major, m=minor) for t in ACTIVE_TREES]
    if any((rctx.root / tree).exists() for tree in active):
        return None
    start = member.get('member_start_head') if record.get('scope') == 'member' else member.get('start_head')
    if not isinstance(start, str) or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', start) is None:
        return None
    from minor_close import archive_link_mapper, rewrite_links, rewrite_mentions
    matches = []
    for tree in active:
        rel = f'{tree}/plans/{name}'
        rc, text = rctx.run([rctx.git, '-C', str(rctx.root), 'show', f'{start}:{rel}'])
        if rc == -1:
            return None
        if rc != 0:
            continue
        versions = list(PLAN_VERSION_RE.finditer(text))
        if len(versions) != 1 or 'v' + '.'.join(versions[0].groups()) != plan.version:
            return None
        moved = archive_link_mapper(rctx.root, tree, archive)
        repaired, _ = rewrite_links(text, rel.rsplit('/', 1)[0], plan.rel.rsplit('/', 1)[0], moved)
        repaired, _ = rewrite_mentions(repaired, tree, archive, markdown=True)
        if ck.plan_hash_text(repaired) != member.get('plan_sha256'):
            return None
        matches.append(Plan(rel, plan.version, plan.order, plan.status, plan.slug, text))
    return matches[0] if len(matches) == 1 else None


def _signed_original_plan(rctx: RepoContext, record: dict, member: dict, plan: Plan, ck: ModuleType) -> Plan | None:
    """The original plan a signed `archived` entry names: its text at the member start.

    The member archive (or the minor close's re-freeze) signed the plan's original path
    (`from`) and frozen hash (`original_sha256`), so the original is read back from git
    and must hash to that value exactly; no tree replay and no active-tree rule apply.
    """
    archived = member.get('archived')
    if not isinstance(archived, dict) or not member_identity_ok(ck, member, plan):
        return None
    source, original = archived.get('from'), archived.get('original_sha256')
    if not isinstance(source, str) or not isinstance(original, str) or Path(source).name != Path(plan.rel).name:
        return None
    if not any(c.get('class') == 'archive-minor' for c in record.get('approvals', {}).get('classes', [])):
        return None
    start = member.get('member_start_head') if record.get('scope') == 'member' else member.get('start_head')
    if not start:
        start = record.get('minor_start_head') if record.get('scope') == 'member' else record.get('start_head')
    if not isinstance(start, str) or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', start) is None:
        return None
    rc, text = rctx.run([rctx.git, '-C', str(rctx.root), 'show', f'{start}:{source}'])
    if rc != 0:
        return None
    versions = list(PLAN_VERSION_RE.finditer(text))
    if len(versions) != 1 or 'v' + '.'.join(versions[0].groups()) != plan.version:
        return None
    if ck.plan_hash_text(text) != original:
        return None
    return Plan(source, plan.version, plan.order, plan.status, plan.slug, text)


def legacy_planned_followon(rctx: RepoContext, record: dict, source_minor: tuple[int, int], item: GapItem | None, *, _decline_evaluation: tuple | None = None) -> str:
    """A frozen legacy recording task plus its verified, unchanged publication body.

    This is only called for explicitly bound ids proven absent at the approved
    start. It does not interpret undocumented historical obligations as closed.
    """
    if (item is None or item.kind != 'DF' or item.sensitive() or item.state not in {'open', 'migrated'}
            or source_minor != minor_of(str(record.get('minor') or 'v0.0'))):
        return 'unmet'
    body = item.body.replace('\r\n', '\n').strip()
    source = re.findall(r'^- \*\*Source phase\*\*: (v\d+\.\d+\.\d+) Phase (\d+), (T\d{3,}) \(planned follow-on record,[^\n]*\)\.?$', body, re.MULTILINE)
    if len(source) != 1 or section_version(item.section) != source[0][0]:
        return 'unmet'
    version, phase, task_id = source[0]
    members = [m for m in record.get('members', []) if m.get('version') == version] if record.get('scope') == 'minor' else [record] if record.get('version') == version else []
    if len(members) != 1:
        return 'unmet'
    import check_plan_completion as ck
    try:
        plans = [p for p in scan_plans(rctx.root, *source_minor) if p.version == version]
    except (MinorMalformed, OSError, ValueError):
        return 'cannot-verify'
    member = members[0]
    if len(plans) != 1 or plans[0].rel != member.get('plan_path'):
        return 'unmet'
    current_plan = plans[0]
    try:
        # BG-20: a frozen plan marked superseded afterwards still holds (the BG-19 rule),
        # and its tasks are read from the frozen text, never from the superseded mark.
        plan_ctx = ck.Context(str(rctx.root / current_plan.rel), rctx.budget)
        frozen = member.get('plan_sha256')
        if not ck.frozen_plan_holds(plan_ctx, frozen):
            return 'unmet'
        if plan_ctx.plan_hash() != frozen:
            approved = ck.approved_plan_text(plan_ctx, plan_ctx.rel, frozen)
            if approved is None:
                return 'unmet'
            current_plan = replace(current_plan, text=approved)
    except (ck.Malformed, OSError, TypeError, ObservationUnavailable):
        return 'cannot-verify'
    original = archived_followon_plan(rctx, record, member, current_plan, ck)
    plan = original or current_plan
    if current_plan.rel.startswith('docs/archives/') and original is None:
        return 'unmet'
    lines = plan.text.splitlines(keepends=True)
    mask, unclosed = fence_mask(lines)
    if unclosed:
        return 'unmet'
    text = ''.join('\n' if mask[n] else line for n, line in enumerate(lines))
    tasks = list(re.finditer(r'^- \[[ xX]\] (T\d{3,}) (.+)$', text, re.MULTILINE))
    matches = [task for task in tasks if task[1] == task_id]
    if len(matches) != 1:
        return 'unmet'
    task = matches[0]
    scope = re.fullmatch(r'Create the (v\d+\.\d+) ledger with the .+ deferral (docs/\S+/known-gaps\.md)', task[2])
    if scope is None or scope[1] != 'v{}.{}'.format(*source_minor) or scope[2] not in ledger_rels(*source_minor):
        return 'unmet'
    phases = list(re.finditer(r'^## Phase (\d+):[^\n]*\n', text, re.MULTILINE))
    preceding = [p for p in phases if p.start() < task.start()]
    if not preceding or preceding[-1][1] != phase:
        return 'unmet'
    headers = list(re.finditer(r'^#### (\d+)\.(\d+) -(?:-)?[^\n]*\n', text, re.MULTILINE))
    preceding = [h for h in headers if h.start() < task.start()]
    if not preceding or preceding[-1][1] != phase:
        return 'unmet'
    end = min([m.start() for m in tasks + headers + phases if m.start() > task.start()] or [len(text)])
    prompts = re.findall(r'^> (.+)$', text[task.end():end], re.MULTILINE)
    if len(prompts) != 1 or not prompts[0].startswith(f'Create `{scope[2]}` in the heading format'):
        return 'unmet'
    title = MIGRATED_RE.sub('', item.title).rstrip()
    title_text = re.sub(r'^\s*(?::|-)\s*', '', title)
    declared = re.findall(r'Add `(DF-\d+) - ([^`]+)`', prompts[0])
    declared = [(gid, name) for gid, name in declared if name == title_text]
    if len(declared) != 1:
        return 'unmet'
    provisional = declared[0][0]
    if provisional != item.gid:
        mapping = f"The plan's provisional {provisional} maps to {item.gid} because inherited {provisional} already exists."
        if body.count(mapping) != 1:
            return 'unmet'
        state, inherited = items_at(rctx, str(record.get('minor_start_head') or record.get('start_head') or ''), source_minor, provisional)
        if state == 'cannot-verify':
            return state
        if len(inherited) != 1:
            return 'unmet'
    state, anchor = completion_anchor(ck, rctx, record, member, _decline_evaluation=_decline_evaluation)
    if state != 'met' or not anchor:
        return 'cannot-verify' if state == 'cannot-verify' else 'unmet'
    command = [rctx.git, '-C', str(rctx.root)]
    rc, oid = rctx.run(command + ['rev-parse', '--verify', f'{anchor}^{{commit}}'])
    oid = oid.strip()
    if rc != 0 or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', oid) is None:
        return 'cannot-verify'
    if anchor.startswith('refs/tags/'):
        rc, local = rctx.run(command + ['rev-parse', anchor])
        if rc != 0:
            return 'cannot-verify'
        rc, remote = rctx.run(command + ['ls-remote', '--tags', 'origin', anchor])
        if rc != 0:
            return 'cannot-verify'
        if remote.split() != [local.strip(), anchor]:
            return 'unmet'
    for older, newer in [(str(member.get('member_start_head') or member.get('start_head') or record.get('start_head') or ''), oid),
                         (oid, 'refs/remotes/origin/' + str(record.get('approvals', {}).get('target_branch') or member.get('target_branch') or ''))]:
        state = _ancestor(rctx, older, newer)
        # BG-22: after a history rewrite the anchor is off the target branch, but its
        # faithful twin (the BG-17 rule, as BG-18 applies it) landed there.
        if state == 'unmet' and older == oid and ck._faithful_twin(rctx, oid, newer):
            state = 'met'
        if state != 'met':
            return state
    rc, published_plan = rctx.run(command + ['show', f'{oid}:{plan.rel}'])
    if rc != 0:
        return 'cannot-verify'
    if ck.plan_hash_text(published_plan) != ck.plan_hash_text(plan.text):
        return 'unmet'
    state, published = committed_ledger(rctx, oid, scope[2])
    if state != 'met':
        return 'cannot-verify'
    entries = [gap for gap in published if gap.gid == item.gid]
    if (len(entries) != 1 or entries[0].state != 'open' or entries[0].sensitive()
            or sum(gap.title == title for gap in published) != 1):
        return 'unmet'
    original_item = entries[0]
    expected_body = original_item.body
    if original is not None:
        from minor_close import rewrite_links, rewrite_mentions
        active = scope[2].rsplit('/', 1)[0]
        archive = ARCHIVE_TREE.format(M=source_minor[0], m=source_minor[1])
        current_rel = archive + '/known-gaps.md'
        def moved(path: str) -> str:
            return archive + path[len(active):] if path == active or path.startswith(active + '/') else path
        expected_body, _ = rewrite_links(expected_body, active, archive, moved)
        expected_body, _ = rewrite_mentions(expected_body, active, archive, markdown=True)
    else:
        current_rel = scope[2]
    try:
        current_items, problems = parse_ledger_full((rctx.root / current_rel).read_text(encoding='utf-8'))
        if problems:
            return 'cannot-verify'
        current = [gap for gap in current_items if gap.gid == item.gid]
    except (OSError, UnicodeError):
        return 'cannot-verify'
    return 'met' if (len(current) == 1 and sum(MIGRATED_RE.sub('', gap.title).rstrip() == title for gap in current_items) == 1 and current[0].body.strip() == body and original_item.title == title
                     and expected_body.replace('\r\n', '\n').strip() == body) else 'unmet'


def planned_followon_copy(source: str, item: GapItem, copy: GapItem, *, source_rel: str | None = None,
                          target_rel: str | None = None) -> bool:
    """One OPEN exact canonical copy, allowing only the native relative-link repair.

    Current recording bodies (`RECORDED_BODY_RE`) accept either the source patch or its
    minor as the migration label; legacy single-line bodies keep their exact source label.
    """
    body = item.body.replace('\r\n', '\n').strip()
    recorded = RECORDED_BODY_RE.fullmatch(body)
    if recorded is not None:
        # The single-plan carry writer names the source patch; the minor writer
        # names its minor. Both labels must identify this exact recording task.
        if (section_version(item.section) != recorded['version']
                or source != 'v{}.{}'.format(*minor_of(recorded['version']))):
            return False
        labels = '|'.join(re.escape(f'{version}#{item.gid}') for version in (source, recorded['version']))
    else:
        labels = re.escape(f'{source}#{item.gid}')
    if source_rel is not None and target_rel is not None:
        from minor_close import rewrite_links
        body, _ = rewrite_links(body, source_rel.rsplit('/', 1)[0], target_rel.rsplit('/', 1)[0], lambda path: path)
        body = body.replace('\r\n', '\n').strip()
    elif source_rel is not None or target_rel is not None:
        return False
    suffix = copy.body.replace('\r\n', '\n').strip().removeprefix(body)
    tail = (r'\n\n- \*\*Migrated from\*\*: (?:' + labels + ')'
            + r' on \d{4}-\d{2}-\d{2} \(reason: user-deferred\)'
            + r'\n- \*\*Migration evidence\*\*: [^\n]+')
    return (item.kind == 'DF' and copy.state == 'open' and copy.kind == item.kind and not copy.sensitive()
            and copy.title == MIGRATED_RE.sub('', item.title).rstrip()
            and re.fullmatch(tail, suffix) is not None)


def migration_gate(
    rctx: RepoContext, record: dict | None, source_minor: tuple[int, int], gid: str,
    current: GapItem | None, *, _decline_evaluation: tuple | None = None,
) -> tuple[str, str]:
    """(status, reason) for whether gap `source#gid` may migrate under `record`.

    The one gate every write and verify path shares. An exact frozen-plan
    recording-only opportunity has its own disposition and leaves future work open.
    Ordinary ids must be in the frozen `gap-migration` list and have existed, open and
    unambiguous, at the record's `start_head`: the approved baseline. A security
    or high-severity item must also be named individually, and sensitivity is
    judged on the baseline text as well as the current text, so editing a
    `**Severity**` line during the run cannot lift the naming requirement.
    """
    pid = "v{}.{}#{}".format(*source_minor, gid)
    if record and T027_FIELD in record and record[T027_FIELD]["page"]["gap"]["id"] == pid:
        import check_plan_completion as ck
        return ("met", "t027-unmeasured") if t027_gap_grant(ck, rctx, record, pid, current) else ("unmet", "t027-disposition-unverified")
    bound, named = migration_class(record)
    if pid not in bound:
        if planned_followon(rctx, record, source_minor, current):
            return "met", "planned-follow-on"
        return "unmet", "migration-not-approved"
    supplemental = historical_scope(record, pid)
    claims = [scope for scope in historical_supplements(record) if pid in scope['request']['ids']]
    if claims and (len(claims) != 1 or supplemental is None):
        return 'unmet', 'supplemental-scope-ambiguous'
    if supplemental is not None and pid in supplemental['request']['ids']:
        status = historical_source_status(rctx, record or {}, pid, current)
        return status, 'supplemental-approved' if status == 'met' else 'supplemental-history-unverified'
    start = str((record or {}).get("minor_start_head") or (record or {}).get("start_head") or "")
    grant = next((g for g in amendment_gap_grants(record) if g["id"] == pid), None)
    if grant is not None:
        start = grant["baseline"]
    if not start:
        return "cannot-verify", "no-start-head"
    status, baseline = items_at(rctx, start, source_minor, gid)
    if status == "unmet":
        legacy = legacy_planned_followon(rctx, record or {}, source_minor, current, _decline_evaluation=_decline_evaluation)
        if legacy == "met":
            return "met", "planned-follow-on"
        if legacy == "cannot-verify":
            return legacy, "planned-followon-history-unreadable"
    if status != "met":
        return status, "created-during-run" if status == "unmet" else "history-unreadable"
    open_then = [item for item in baseline if item.state == "open"]
    if len(open_then) != 1:
        return "unmet", "not-open-at-start" if not open_then else "gap-ambiguous"
    if (open_then[0].sensitive() or (current is not None and current.sensitive())) and pid not in named:
        return "unmet", "security-not-named"
    return "met", "approved"


# Recovery is limited to these already published dispositions and original authorities.
# It never authorizes a new write, extends a bound, or changes a native record.
V414_CARRY_RECONCILIATION = {
    "minor_key": "8d590b2e3417c12ec5a7feeae6c28be68447158dae645353f30390e4e60b14ae",
    "minor_nonce": "67bf1ecccb04e9a42741f95dc27cb5eb",
    "minor_page": "b45332eb70acb1399b880a92f8f6d8e56e3bbe1de829bf4aa19d564c58bbb34b",
    "start": "317dc4b8fad5e2ee3a3a7a033744d86e2e28376e",
    "last_key": "a338088bb90e5344dcf11d0230356213886803bf969f14751aa9b142a1967770",
    "last_nonce": "26d619e3fbb1eaa46d17046305717573",
    "last_page": "e1ac363d4abad66fbd55bf98c8939c49c0ba744c815ef33491b2e45eed35ba0d",
    "plan": "docs/archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md",
    "plan_hash": "1f831caa2f0ad8dabf3e01623520406c4a9d6351f893c4cf8f1c8a6267008e44",
    "branch": "feat/v4.14.8-plain-english-replies-and-source-labels",
    "release": "befcbfabae6d9042c3437d617af3724416644696",
    "target": "v4.15.0",
}
V414_CARRIED_IDS = {
    "BG-30": "BG-3", "BG-29": "BG-4", "DF-45": "DF-36", "MT-17": "MT-5",
    "DF-46": "DF-37", "DF-47": "DF-38", "WN-38": "WN-25", "MT-18": "MT-6",
    "WN-39": "WN-26", "WN-40": "WN-27", "MT-19": "MT-7", "QG-10": "QG-4", "QG-11": "QG-5",
}


def _published_carry_plan(ck, rctx: RepoContext, binding: dict, repo: str, tag: str) -> dict | None:
    """Authenticate the original single-plan owner, its live record and its published release."""
    path = ck._runs_dir() / (binding["last_key"] + ".json")
    last = ck.read_record(rctx, path)
    approvals = (last or {}).get("approvals") or {}
    if not isinstance(approvals, dict) or not isinstance(approvals.get("classes"), list):
        return None
    key = ck._secret(create=False)
    signature = (last or {}).get("approvals_hmac")
    if (not last or key is None or not isinstance(signature, str)
            or re.fullmatch(r"[0-9a-f]{64}", signature) is None
            or not hmac.compare_digest(signature, _sign(ck, last, key))):
        return None
    blockers = last.get("blockers", [])
    if not isinstance(blockers, list) or any(not isinstance(blocker, dict) or blocker.get("open") for blocker in blockers):
        return None
    if (not last or last.get("schema") != 1 or last.get("repo") != repo
            or last.get("nonce") != binding["last_nonce"] or last.get("plan") != binding["plan"]
            or last.get("plan_sha256") != binding["plan_hash"]
            or approvals.get("page_sha256") != binding["last_page"]
            or approvals.get("repo") != repo or approvals.get("source_branch") != binding["branch"]
            or approvals.get("target_branch") != "develop" or not ck._has_class(last, "carry-gaps")):
        return None
    try:
        root = Path(last.get("repo_root", ""))
        if (ck.record_key(root, last["repo"].lower(), "plan:" + binding["plan"]) != path.stem
                or not root.is_absolute() or str(root.resolve()) != str(root) or last.get("worktree") != str(root)):
            return None
    except (OSError, TypeError, ValueError):
        return None
    try:
        ctx = ck.Context(str(root / binding["plan"]), rctx.budget)
        state = ck._load_schema1(ctx, last, None, ck.RecordState())
    except (ck.Malformed, OSError, ValueError):
        return None
    if (state.record is None or state.forced is not None or ctx.key_repo != last["repo"].lower()
            or rctx.key_repo != last["repo"].lower()
            or not (common := _common_dir(rctx, rctx.root)) or common != _common_dir(rctx, root)):
        return None
    rc, tag_commit = rctx.run([rctx.git, "--no-replace-objects", "-C", str(rctx.root), "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"])
    if rc == -1:
        raise ObservationUnavailable("migration.publication")
    if rc != 0 or tag_commit.strip() != binding["release"]:
        return None
    publications = _memo(rctx, "_published_carry")
    publication_key = (last["repo"], binding["release"], tag)
    publication = publications.get(publication_key) or shipped(ck, rctx, last["repo"], tag)
    if publication == "cannot-verify":
        raise ObservationUnavailable("migration.publication")
    if publication != "met":
        return None
    publications[publication_key] = publication
    return last


V217_CARRY_RECONCILIATION = {
    "minor_key": "b01ca91820c42a99c320cfc30e47afa7b07fac56c6d760e98259cc6490913816",
    "minor_nonce": "cd8ced1a69e505c7e3824bdb5a15be65",
    "minor_page": "97dfa7a67d9b646ef19aa191741fb0b3921cc0c99e130f3de9226cb527841d93",
    "start": "1c5ca6fbba1a2b17c4ac538b620e3cd185fe47cf",
    "last_key": "5d2aec715bf4f249df3e0a80de257d4fd62f68eb1c9da6917c80f89af514710b",
    "last_nonce": "37213638357f0c7838e9e178ac7947e5",
    "last_page": "342398082e2bc915c72020a99d70b41a447f4a65a366339664f5bd5c1007ac83",
    "plan": "docs/releases/v2/v2.17/plans/v2.17.0-local-product-completion.md",
    "plan_hash": "0870940e84cee4eeb7a9b3f9637abe1bbd8381e3c768c3064e37878f1ee08c39",
    "branch": "codex/v217-local-agent-completion",
    "release": "21d2327e679d43a5a3ed67ba2aa822221f4fe30b",
}


def _v217_parent(ck, rctx: RepoContext) -> dict | None:
    """Authenticate the original minor independently of a projected member."""
    binding = V217_CARRY_RECONCILIATION
    repo = "bendourthe/Nexus-AI"
    parent = ck.read_record(rctx, ck._runs_dir() / (binding["minor_key"] + ".json"))
    if (not parent or parent.get("repo") != repo or parent.get("nonce") != binding["minor_nonce"]
            or parent.get("start_head") != binding["start"]
            or (parent.get("approvals") or {}).get("page_sha256") != binding["minor_page"]
            or not _verified(ck, rctx, "v2.17", parent, minor_protocol=MINOR_AMENDMENT_PROTOCOL,
                             execution_protocol=MINOR_EXECUTION_PROTOCOL)):
        return None
    members = effective_members(ck, parent)
    if sorted(m["version"] for m in members) != ["v2.17.0", "v2.17.2"]:
        return None
    root = Path(parent["repo_root"])
    if (ck.record_key(root, repo.lower(), "minor:v2.17") != binding["minor_key"]
            or not (common := _common_dir(rctx, rctx.root)) or common != _common_dir(rctx, root)):
        return None
    return parent


V217_HOLD = frozenset({"T005", "T006", "T007", "T009", "T010"})
V217_HOLD_EVIDENCE = (
    "docs/releases/v2/v2.17/development/v2.17.2-runtime-qualification.md",
    "docs/releases/v2/v2.17/development/v2.17.2-embedding-eval-rerun.md",
    "docs/releases/v2/v2.17/development/v2.17.2-last-phase-evidence.md",
)


def _v217_identity(member: dict, plan: str, digest: str) -> bool:
    """The signed archive preserves the original identity while re-freezing repaired links."""
    archived = member.get("archived")
    if archived is None:
        return member.get("plan_path") == plan and member.get("plan_sha256") == digest
    return (isinstance(archived, dict) and archived.get("from") == plan
            and archived.get("original_sha256") == digest
            and member.get("plan_path") == plan.replace("docs/releases/", "docs/archives/", 1))


def v217_hold_tasks(ck, ctx, record: dict | None) -> frozenset[str]:
    """Q2 and Q3 skip scoring after failed qualification. Never mark those tasks executed."""
    repo, tag = "bendourthe/Nexus-AI", "v2.17.2"
    release = "c18f42b39b5839c4de5d22bf44d702de7bc04317"
    plan = "docs/releases/v2/v2.17/plans/v2.17.2-adoption-november-model-wave.md"
    active, archive = "docs/releases/v2/v2.17", "docs/archives/v2/v2.17"
    if (not record or record.get("version") != tag or record.get("repo") != repo
            or record.get("scope") != "member" or ctx.key_repo != repo.lower() or ctx.rel != record.get("plan_path")
            or not _v217_identity(record, plan, "90f2f675b1f9481b0bec6588e5d0e65b52643758af6690ac69facdbd7b79f378")
            or (ctx.rel != plan and ck.plan_hash_text(ctx.text) != record.get("plan_sha256"))
            or [tid for tid, checked, _ in ctx.tasks if not checked] != sorted(V217_HOLD)):
        return frozenset()
    parent = _v217_parent(ck, ctx)
    if not parent or ck.project(parent, tag) != record:
        return frozenset()
    rc, sha = ctx.run([ctx.git, "--no-replace-objects", "-C", str(ctx.root), "rev-parse",
                       "--verify", f"refs/tags/{tag}^{{commit}}"])
    if rc or sha.strip() != release or shipped(ck, ctx, repo, tag) != "met":
        return frozenset()
    ref = f"refs/tags/{tag}^{{}}"
    rc, remote = ctx.run([ctx.git, "-C", str(ctx.root), "ls-remote", "--tags", "origin", ref])
    if rc or remote.split() != [release, ref]:
        return frozenset()
    for rel in (plan, *V217_HOLD_EVIDENCE):
        status, published = _ledger_blob(ctx, release, rel, no_replace=True)
        current_rel = rel if ctx.rel == plan else rel.replace(active, archive)
        path = ctx.root / current_rel
        try:
            if (status != "met" or path.resolve(strict=True) != path or not path.is_file()
                    or path.stat().st_size > 1024 * 1024):
                return frozenset()
            current = path.read_text(encoding="utf-8")
            if rel == plan and current != ctx.text:
                return frozenset()
            published = published.replace("\r\n", "\n")
            if current_rel != rel:
                current = archive_normalized_plan(current, current_rel, archive, active)
                published = archive_normalized_plan(published, rel, archive, active)
            if current != published:
                return frozenset()
        except (OSError, UnicodeError, RuntimeError):
            return frozenset()
    return V217_HOLD


def _v217_snapshot(rctx: RepoContext, record: dict, ledgers: list[Ledger]) -> tuple | None:
    """One read-only snapshot per ledger pass. A projected member cannot prove its own authority."""
    import check_plan_completion as ck
    from minor_close import rewrite_links, rewrite_mentions

    binding = V217_CARRY_RECONCILIATION
    repo = "bendourthe/Nexus-AI"
    parent = _v217_parent(ck, rctx)
    if not parent:
        return None
    members = effective_members(ck, parent)
    member = next(m for m in members if m["version"] == "v2.17.0")
    if (not _v217_identity(member, binding["plan"], binding["plan_hash"])
            or record != (ck.project(parent, "v2.17.0") if record.get("scope") == "member" else parent)):
        return None
    last = _published_carry_plan(ck, rctx, binding, repo, "v2.17.0")
    if last is None:
        return None
    named = _carry_named(_carry_entry(last) or {})
    indexes = []
    active, archived = "docs/releases/v2/v2.17", "docs/archives/v2/v2.17"

    def moved(rel):
        return archived + rel[len(active):] if rel == active or rel.startswith(active + "/") else rel

    for minor in ((2, 17), (2, 18)):
        matching = [ledger for ledger in ledgers if ledger.minor == minor]
        if len(matching) != 1 or matching[0].problems:
            return None
        current = matching[0]
        rel = f"docs/releases/v2/v2.{minor[1]}/known-gaps.md"
        status, blob = _ledger_blob(rctx, binding["release"], rel, no_replace=True)
        if status == "cannot-verify":
            raise ObservationUnavailable("migration.publication")
        if status != "met":
            return None
        for text, path in ((blob, rel), (current.text, current.rel)):
            text, _ = rewrite_links(text.replace("\r\n", "\n"), path.rsplit("/", 1)[0],
                                    moved(path).rsplit("/", 1)[0], moved)
            text, _ = rewrite_mentions(text, active, archived, markdown=True)
            items, problems = parse_ledger_full(text)
            index = {i.gid: i for i in items}
            if problems or len(index) != len(items):
                return None
            indexes.append(index)
    return named, *indexes


def _v217_match(snapshot: tuple, item: GapItem, target: GapItem) -> bool:
    """Compare the published carry itself. Later resolution is a separate decision."""
    named, source, present, destination, current = snapshot
    old, now = source.get(item.gid), present.get(item.gid)
    sent, received = destination.get(target.gid), current.get(target.gid)
    if not old or not now or not sent or not received:
        return False
    if (old.state != "migrated" or old.target != "v2.18.0" or sent.state != "open"
            or section_version(old.section) != "v2.17.0" or section_version(sent.section) != "v2.18.0"
            or (old.title, old.body, old.section) != (now.title, now.body, now.section)
            or sent.section != received.section or sent.provenance() != received.provenance()
            or ("v2.17", item.gid, "user-deferred") not in sent.provenance()):
        return False
    if any(i.sensitive() for i in (old, now, sent, received)) and f"v2.17#{item.gid}" not in named:
        return False
    if (sent.title, sent.body) == (received.title, received.body):
        return True
    # The DF-115 anchor belongs to the following heading but the parser attaches it to QG-9.
    if target.gid == "QG-9" and sent.title == received.title:
        return received.body == sent.body + '<a id="df-115---candidate-runtime-compatibility-blocks-scoring"></a>\n'
    if target.gid == "DF-115" and item.gid == "DF-129" and received.state == "resolved":
        return (received.title == sent.title + " - RESOLVED 2026-12-09 (watch)"
                and received.body == sent.body + "- **Disposition (2026-12-09)**: Closed as the approved "
                "compatibility watch. Reopen when the reference host is quiet and an authorized isolated Ollama "
                "instance can serve the candidate. See the [rerun conditions]"
                "(../../../archives/v2/v2.17/development/v2.17.2-embedding-eval-rerun.md).\n\n")
    return False


def reconciled_v414_carry(
    rctx: RepoContext, record: dict | None, ledgers: list[Ledger], ledger: Ledger, item: GapItem,
    copy: GapItem,
) -> bool:
    """Read only: authenticate the original runs and their exact published carry pair.

    The seven frozen members remain mandatory. The later plan's signed carry
    approval is insufficient alone: mutable copies must match immutable release
    content, after only the native archive's path repairs and newline conversion.
    """
    import check_plan_completion as ck
    from minor_close import rewrite_links, rewrite_mentions

    binding = V414_CARRY_RECONCILIATION
    if (not record or record.get("schema") != 2 or record.get("scope") != "minor"
            or record.get("minor") != "v4.14" or record.get("repo") != "bendourthe/Nexus-Hub"
            or record.get("nonce") != binding["minor_nonce"] or record.get("start_head") != binding["start"]
            or (record.get("approvals") or {}).get("page_sha256") != binding["minor_page"]
            or ledger.minor != (4, 14) or item.gid not in V414_CARRIED_IDS
            or item.state != "migrated" or item.target != binding["target"]
            or copy.gid != V414_CARRIED_IDS[item.gid] or copy.state != "open"
            or item.sensitive() or copy.sensitive() or ledger.problems):
        return False
    if sorted(str(m.get("version")) for m in record.get("members", []) if isinstance(m, dict)) != [
        f"v4.14.{patch}" for patch in range(7)
    ]:
        return False
    parent_path = getattr(record, "record_path", rctx.scoped_record_path("minor:v4.14"))
    if parent_path.stem != binding["minor_key"] or not _verified(ck, rctx, "v4.14", record, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL):
        return False
    if _published_carry_plan(ck, rctx, binding, "bendourthe/Nexus-Hub", "v4.14.8") is None:
        return False
    active, archived = "docs/releases/v4/v4.14", "docs/archives/v4/v4.14"

    def moved(rel: str) -> str:
        return archived + rel[len(active):] if rel == active or rel.startswith(active + "/") else rel

    def canonical(text: str, rel: str) -> list[GapItem]:
        text, _ = rewrite_links(text.replace("\r\n", "\n"), rel.rsplit("/", 1)[0], moved(rel).rsplit("/", 1)[0], moved)
        text, _ = rewrite_mentions(text, active, archived, markdown=True)
        items, problems = parse_ledger_full(text)
        return [] if problems else items

    targets = [target for target in ledgers if target.minor == (4, 15)]
    if len(targets) != 1 or targets[0].problems or len([source for source in ledgers if source.minor == (4, 14)]) != 1:
        return False
    for rel, current_ledger, current in ((active + "/known-gaps.md", ledger, item),
                                         ("docs/releases/v4/v4.15/known-gaps.md", targets[0], copy)):
        status, text = _ledger_blob(rctx, binding["release"], rel, no_replace=True)
        if status == "cannot-verify":
            raise ObservationUnavailable("migration.publication")
        if status != "met":
            return False
        published = [old for old in canonical(text, rel) if old.gid == current.gid]
        present = [now for now in canonical(current_ledger.text, current_ledger.rel) if now.gid == current.gid]
        if len(published) != 1 or len(present) != 1:
            return False
        old, now = published[0], present[0]
        if (old.title, old.body, section_version(old.section)) != (now.title, now.body, section_version(now.section)):
            return False
        if old.sensitive() or now.sensitive():
            return False
    return plan_migration_met(ledgers, ledger, item, proof_cache=rctx.migration_proof_lines)


def verify_migration(
    rctx: RepoContext, record: dict | None, run_token: str,
    ledgers: list[Ledger], ledger: Ledger, item: GapItem, *, _decline_evaluation: tuple | None = None,
    _carry_pass: dict | None = None,
) -> tuple[str, str]:
    """(status, reason id) for one `- MIGRATED to vX.Y.Z` item in the gap scope.

    A migration only moves forward: its target is a later minor's `.0`, so a marker
    naming its own minor or an earlier one (a self-marker, or a cycle between two
    minors) never verifies. The copy must exist in the target ledger with matching
    provenance. A copy in a minor at or below the run's minor is itself in the gap
    scope and is judged on its own (open, resolved, or migrated forward again), which
    covers a gap an earlier run migrated into this one. A target beyond the run's
    minor must be exactly the next minor, with the id in the record's frozen list
    (and individually named when security or high-severity), a reason from the
    closed set, and the item present at the minor record's `start_head`.
    """
    source = ledger.token()
    target = str(item.target)
    target_minor = minor_of(target)
    if target_minor <= ledger.minor:
        return "unmet", "migration-not-forward"
    if not target.endswith(".0"):
        return "unmet", "migration-target-not-minor-start"
    pid = source + '#' + item.gid
    if record and T027_FIELD in record and record[T027_FIELD]["page"]["gap"]["id"] == pid:
        if target != "v4.16.0":
            return "unmet", "t027-destination-not-approved"
    claims = [scope for scope in historical_supplements(record) if pid in scope['request']['ids']]
    if claims and (len(claims) != 1 or target != claims[0]['request']['destination']):
        return 'unmet', 'supplemental-destination-not-approved'
    copy_reason, found = migration_copy_status(
        ledgers, target, ledger, item, allow_carried=True,
        require_reason=target_minor > minor_of(run_token),
        proof_cache=rctx.migration_proof_lines,
    )
    if copy_reason == 'migration-target-ambiguous':
        source_version = section_version(item.section)
        if (source_version is not None and minor_of(source_version) == ledger.minor
                and sum(other.gid == item.gid for other in ledger.items) > 1
                and sum(other.gid == item.gid and section_version(other.section) == source_version
                        for other in ledger.items) == 1):
            precise_reason, precise_copy = migration_copy_status(
                ledgers, target, ledger, item, label=source_version + '#' + item.gid, allow_carried=True,
                require_reason=target_minor > minor_of(run_token), proof_cache=rctx.migration_proof_lines)
            if precise_copy is not None:
                copy_reason, found = precise_reason, precise_copy
    if found is None:
        return "unmet", copy_reason
    if target_minor <= minor_of(run_token):
        if copy_reason != "migration-copy-complete":
            return ("cannot-verify" if copy_reason == "migration-target-malformed" else "unmet"), copy_reason
        return "met", "in-scope-copy"
    if "v{}.{}".format(*target_minor) != next_minor(run_token):
        return "unmet", "migration-target-not-next-minor"
    copy = found[1]
    gate, reason = migration_gate(rctx, record, ledger.minor, item.gid, item, _decline_evaluation=_decline_evaluation)
    if (gate == "unmet" and reason == "migration-not-approved" and record
            and record.get("repo") == "bendourthe/Nexus-AI" and run_token == "v2.17"
            and ledger.minor == (2, 17) and target == "v2.18.0" and copy_reason == "migration-copy-complete"):
        cache = {} if _carry_pass is None else _carry_pass
        if "v2.17" not in cache:
            cache["v2.17"] = _v217_snapshot(rctx, record, ledgers)
        if cache["v2.17"] and _v217_match(cache["v2.17"], item, copy):
            gate, reason = "met", "published-plan-carry"
    if (gate == "unmet" and reason == "migration-not-approved"
            and reconciled_v414_carry(rctx, record, ledgers, ledger, item, copy)):
        gate, reason = "met", "published-plan-carry"
    if gate != "met":
        return gate, reason
    if reason == "planned-follow-on" and not planned_followon_copy(source, item, copy, source_rel=ledger.rel, target_rel=found[0].rel):
        return "unmet", "planned-followon-copy-altered"
    if copy_reason != "migration-copy-complete":
        return ("cannot-verify" if copy_reason == "migration-target-malformed" else "unmet"), copy_reason
    reasons = [r for m, i, r in copy.provenance() if m == source and i == item.gid]
    if record and T027_FIELD in record and record[T027_FIELD]["page"]["gap"]["id"] == pid and reasons != ["user-deferred"]:
        return "unmet", "t027-migration-reason-not-approved"
    if not reasons or reasons[-1] not in MIGRATION_REASONS:
        return "unmet", "migration-reason-invalid"
    explicit = next((g for g in amendment_gap_grants(record) if g["id"] == f"{source}#{item.gid}"), None)
    if explicit is not None and reasons[-1] != explicit["reason"]:
        return "unmet", "migration-reason-outside-amendment"
    return "met", "approved-migration"


def record_branches(record: dict | None) -> set[str]:
    return {str(m.get("source_branch")) for m in (_all_members(record) if record else []) if isinstance(m, dict)}


def current_branch(rctx: RepoContext) -> str:
    return rctx._git_out("symbolic-ref", "--quiet", "--short", "HEAD")


def _collect_branches(value: object, found: set[str]) -> None:
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "source_branch" and isinstance(inner, str):
                found.add(inner)
            else:
                _collect_branches(inner, found)
    elif isinstance(value, list):
        for inner in value:
            _collect_branches(inner, found)


def live_branches(ck: ModuleType, rctx: RepoContext, record: dict | None, repo: str) -> set[str] | None:
    """Branches that belong to live work: checked out in another worktree, named by a
    live run record other than this run's, or the head of an open pull request. None
    when any of the three cannot be read. A stale branch is none of these."""
    names: set[str] = set()
    rc, listing = rctx.run([rctx.git, "-C", str(rctx.root), "worktree", "list", "--porcelain"])
    if rc != 0:
        return None
    for block in listing.split("\n\n"):
        lines = block.splitlines()
        path = next((l[len("worktree "):] for l in lines if l.startswith("worktree ")), None)
        branch = next((l[len("branch refs/heads/"):] for l in lines if l.startswith("branch refs/heads/")), None)
        if path and branch and Path(path).resolve() != rctx.root:
            names.add(branch)
    own_nonce = (record or {}).get("nonce")
    for path in authority_records(
        ck, rctx, lambda r: r.get("schema") != ck.SCHEMA_MINOR or _minor_record_live(ck, r),
    ):
        other = ck.read_record(rctx, path)
        if other is None or (own_nonce and other.get("nonce") == own_nonce):
            continue
        live = ck.record_live(rctx, path)[0] if other.get("schema") == ck.SCHEMA else _minor_record_live(ck, other)
        if live:
            _collect_branches(other, names)
    if not rctx.gh or not repo:
        return None
    rc, out = rctx.run([rctx.gh, "pr", "list", "--repo", repo, "--state", "open",
                        "--limit", "1000", "--json", "headRefName"])
    try:
        pulls = json.loads(out) if rc == 0 else None
    except ValueError:
        pulls = None
    if not isinstance(pulls, list) or len(pulls) >= 1000:
        return None
    names.update(str(p.get("headRefName")) for p in pulls if isinstance(p, dict) and p.get("headRefName"))
    return names


def unmerged_changes(rctx: RepoContext, integration: str, exempt: set[str]) -> dict[str, set[str] | None] | None:
    """{branch: paths it changes} for every branch (local, remote-tracking, or live on
    origin) whose tip is not merged into the integration ref, except the exempt ones.
    None when git cannot tell, including a live remote tip whose history is not local.
    A branch sharing no history with the integration ref maps to None (changes unknown)."""
    rc, out = rctx.run(
        [rctx.git, "-C", str(rctx.root), "for-each-ref", "--format=%(objectname) %(refname)",
         "refs/heads/", "refs/remotes/origin/"]
    )
    if rc != 0:
        return None
    tips: list[tuple[str, str]] = []
    for line in out.splitlines():
        sha, _, ref = line.partition(" ")
        tips.append((ref.removeprefix("refs/heads/").removeprefix("refs/remotes/origin/"), sha))
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-remote", "--heads", "origin"])
    if rc != 0:
        return None
    for line in out.splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith("refs/heads/"):
            tips.append((ref.removeprefix("refs/heads/"), sha))
    changed: dict[str, set[str]] = {}
    for name, sha in dict.fromkeys(tips):
        if name in exempt or name == "HEAD" or _merged(rctx, sha, integration):
            continue
        rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "diff", "--name-only", f"{integration}...{sha}"])
        if rc != 0:
            # BG-21: a branch sharing no history with the integration ref (left over
            # from a history rewrite) has no listable changes; mark them unknown.
            base_rc, base = rctx.run([rctx.git, "-C", str(rctx.root), "merge-base", integration, sha])
            if base_rc == 1 and not base.strip():
                changed[name] = None
                continue
            return None
        if name in changed and changed[name] is None:
            continue
        changed.setdefault(name, set()).update(line.strip() for line in out.splitlines() if line.strip())
    return changed


def run_exempt_branches(rctx: RepoContext, token: str, record: dict | None) -> tuple[str, set[str], set[str]]:
    """(target branch, the run's own branches, branches never counted as another's)."""
    target = str(((record or {}).get("approvals") or {}).get("target_branch") or "develop")
    ours = record_branches(record) | {current_branch(rctx), f"chore/close-{token}"}
    return target, ours, ours | {target, "main", "master"}


def _owned_by_live_run(
    ck: ModuleType, rctx: RepoContext, plan: Plan, live: set[str], own: Path | None,
) -> bool:
    """A live per-plan record or runner lock, another live minor record listing the
    version, or a live `feat/<version>-*` branch."""
    for path in plan_records(ck, rctx, plan.rel):
        if ck.lock_live(path) or (path.is_file() and ck.record_live(rctx, path)[0]):
            return True
    if other_minor_owns(ck, rctx, plan.version, own):
        return True
    return any(name.startswith(f"feat/{plan.version}-") for name in live)


def excluded_ledgers(
    ck: ModuleType, rctx: RepoContext, token: str, record: dict | None, ledgers: list[Ledger],
) -> dict[str, str] | None:
    """{ledger rel: reason} for ledgers another live run is working on, or None when unknown.

    Never the run's own minor. A ledger of an earlier minor is excluded when a live
    branch (see `live_branches`) that is not merged into the integration branch
    changes it (`changed-on-live-branch`), or when a live run owns a not-done plan of
    its minor (`owned-by-another-run`). A stale unmerged branch excludes nothing.
    """
    if rctx.budget.remaining() <= 0:
        return None
    run_minor = minor_of(token)
    others = [l for l in ledgers if l.minor != run_minor]
    if not others:
        return {}
    target, ours, exempt = run_exempt_branches(rctx, token, record)
    integration = _integration_ref(rctx, target)
    if integration is None:
        return None
    changes = unmerged_changes(rctx, integration, exempt)
    if changes is None:
        return None
    live_cache: list[set[str] | None] = []

    def live() -> set[str] | None:
        if not live_cache:
            repo = hosting_repo(ck, rctx, (record or {}).get("repo"))
            live_cache.append(live_branches(ck, rctx, record, repo))
        return live_cache[0]

    excluded: dict[str, str] = {}
    rels = {l.rel for l in others}
    for name, files in changes.items():
        if files is None:
            # BG-21: changes unknown (no shared history). A stale branch excludes
            # nothing; live work whose changes cannot be read leaves the scope unknown.
            branches = live()
            if branches is None or name in branches:
                return None
            continue
        if not files & rels:
            continue
        branches = live()
        if branches is None:
            return None
        if name in branches:
            for rel in files & rels:
                excluded.setdefault(rel, "changed-on-live-branch")
    own_path = (record.record_path if isinstance(record, ck.MinorSnapshot)
                else record_file(ck, rctx, token) if record is not None else None)
    for minor in sorted({l.minor for l in others}):
        try:
            plans = scan_plans(rctx.root, *minor, strict=False)
        except MinorMalformed:
            return None  # an unreadable plan: who owns it cannot be told
        pending = [p for p in plans if p.status not in DONE_STATUSES]
        if not pending:
            continue
        branches = live()
        if branches is None:
            return None
        if any(_owned_by_live_run(ck, rctx, plan, branches - ours, own_path) for plan in pending):
            for ledger in others:
                if ledger.minor == minor:
                    excluded.setdefault(ledger.rel, "owned-by-another-run")
    return excluded if rctx.budget.remaining() > 0 else None


def gaps_minor_status(
    ck: ModuleType, rctx: RepoContext, token: str, record: dict | None,
    loaded: tuple[list[Ledger], list[str]] | None = None,
) -> tuple[str, list[str]]:
    """(`gaps.minor` status, notices of fixed ids and repository-relative paths only).

    Met when every item in every ledger for a version at or below the run's minor
    (canonical, legacy, and archive layouts) is resolved or verifiably migrated.
    Ledgers for later versions are out of scope, so a migrated copy there never
    reopens the verdict. There is no deferrable state. `cannot-verify` when a ledger is
    unreadable or has a parse problem, when the scope cannot be decided, or when a
    ledger excluded for another live run's work still holds an open item. `loaded`
    supplies the ledgers (the minor verdict passes those on the integration branch);
    without it the working tree is read, as `minor_close.py status` does on the
    closing branch.
    """
    parse_minor(ck, token)
    run_minor = minor_of(token)
    ledgers, unreadable = loaded if loaded is not None else load_ledgers(rctx.root)
    notices = [f"gaps.minor unreadable {rel}" for rel in unreadable]
    if unreadable:
        return "cannot-verify", notices
    scope = [l for l in ledgers if l.minor <= run_minor]
    carry_pass = {}
    excluded = excluded_ledgers(ck, rctx, token, record, scope)
    if excluded is None:
        return "cannot-verify", notices + ["gaps.minor scope undecidable"]
    unmet = unknown = False
    for ledger in scope:
        for problem in ledger.problems:
            notices.append(f"gaps.minor unparsed {ledger.rel} ({problem})")
            unknown = True
        if ledger.rel in excluded:
            notices.append(f"gaps.minor excluded {ledger.rel} ({excluded[ledger.rel]})")
            if any(i.state != "resolved" for i in ledger.items):
                notices.append(f"gaps.minor excluded {ledger.rel} still holds open items")
                unknown = True
            continue
        for item in ledger.items:
            if item.state == "resolved":
                continue
            if item.state == "open":
                notices.append(f"gaps.minor open {ledger.token()}#{item.gid}")
                unmet = True
                continue
            verdict, reason = verify_migration(rctx, record, token, ledgers, ledger, item, _carry_pass=carry_pass)
            if verdict != "met":
                notices.append(f"gaps.minor migration {ledger.token()}#{item.gid} {reason}")
                unmet = unmet or verdict == "unmet"
                unknown = unknown or verdict != "unmet"
    return ("unmet" if unmet else "cannot-verify" if unknown else "met"), notices


def archive_minor_status(ck: ModuleType, rctx: RepoContext, token: str, record: dict | None) -> str:
    """`archive.minor`: `unmet` without an `archive-minor` approval (a minor completes
    only once archived, so the absence is never `n/a`); else met when every active tree
    of the minor is absent on the integration branch and the archive tree is present
    there (the remote-tracking ref first, then the local branch)."""
    classes = ((record or {}).get("approvals") or {}).get("classes") or []
    if not any(isinstance(c, dict) and c.get("class") == "archive-minor" for c in classes):
        return "unmet"
    major, minor = parse_minor(ck, token)
    target = str(((record or {}).get("approvals") or {}).get("target_branch") or "develop")
    ref = _integration_ref(rctx, target)
    if ref is None:
        return "cannot-verify"

    def present(path: str) -> bool | None:
        rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-tree", "--name-only", ref, "--", path])
        return None if rc != 0 else bool(out.strip())

    for tree in ACTIVE_TREES:
        state = present(tree.format(M=major, m=minor))
        if state is None:
            return "cannot-verify"
        if state:
            return "unmet"
    state = present(ARCHIVE_TREE.format(M=major, m=minor))
    return "cannot-verify" if state is None else ("met" if state else "unmet")


def task_origin(version: str, path: str, archived: object) -> str | None:
    """The original location of a task path a member archive or the minor close re-pointed at
    the archive: the same path under the active tree beside the signed original plan path.
    It mirrors the layout, so a folder or glob path maps the same way as a file."""
    source = archived.get("from") if isinstance(archived, dict) else None
    major, minor = minor_of(version)
    dest = ARCHIVE_TREE.format(M=major, m=minor)
    if not isinstance(source, str) or "/plans/" not in source or not path.startswith(dest + "/"):
        return None
    return source.rsplit("/plans/", 1)[0] + path[len(dest):]


def archive_task_status(rctx: RepoContext, version: str, path: str, start: str, record: dict) -> str:
    """`task.T###` in a minor where a member archive or the minor close happened.

    An archive rewrites task-line paths and shared tracker files, and its own commit
    creates or deletes them, so it must never count as anyone's task work. Git pathspec
    matching is kept (a folder or glob path matches as before); the path's original
    location is searched too, and every excluded commit of the `Landing` is dropped. A
    task line on the paths of an archive the history could not verify is `cannot-verify`.
    """
    landing = archive_landing(rctx, record)
    if landing is None:
        return "cannot-verify"
    return _archive_path_status(rctx, version, path, start, record, landing)


def archive_task_batch(rctx: RepoContext, version: str, paths: list[str], start: str, record: dict) -> dict[str, str]:
    """Share one verified landing and deadline across independent read-only Git queries."""
    landing = archive_landing(rctx, record)
    if landing is None:
        return dict.fromkeys(paths, "cannot-verify")

    def check(path: str) -> str:
        return _archive_path_status(rctx, version, path, start, record, landing)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip(paths, pool.map(check, paths)))


def _archive_path_status(rctx: RepoContext, version: str, path: str, start: str, record: dict, landing: Landing) -> str:
    origin = task_origin(version, path, record.get("archived"))
    specs = [path, *((origin,) if origin else ())]
    extra = getattr(rctx, "task_exclude", None)
    window = ["HEAD", f"^{start}", f"^{extra}"] if extra else [f"{start}..HEAD"]
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "log", "--full-history", "--format=%H", *window, "--", *specs])
    if rc != 0:
        return "cannot-verify"
    shas = set(out.split())
    if uncertain_for(landing, specs, shas):
        return "cannot-verify"
    return "met" if shas - landing.excluded else "unmet"


def archive_member_status(ck: ModuleType, rctx: RepoContext, record: dict, member: dict) -> str:
    """`<version>:archive.member` (completion contract, "Member archive").

    `n/a` without the `archive-member` approval. Met once `archive.minor` is met (the
    final archive moves every member), or when, on the integration branch, the signed
    `archived.plan_path` hashes to `archived.plan_sha256` and no active tree of the
    minor still lists a path this member owns.
    """
    if "archive-member" not in {c.get("class") for c in member_classes(record, member)}:
        return "n/a"
    token = str(record.get("minor"))
    archived = member.get("archived")
    ref = _integration_ref(rctx, _target(record))
    if archive_entries(archived) is not None:
        # A signed member archive counts only through a verified archive commit the
        # integration branch reaches; one that landed rewritten (amended, rebased,
        # squash-merged, changed by a hook) is never read as archived.
        landing = archive_landing(rctx, record, ref) if ref else None
        version = str(member.get("version"))
        if landing is None:
            return "cannot-verify"
        if version not in landing.verified:
            landed = any(commit is None and paths == frozenset(archive_entries(archived) or {})
                         for commit, paths in landing.uncertain)
            return "cannot-verify" if landed else "unmet"
    if archive_minor_status(ck, rctx, token, record) == "met":
        return "met"
    if not isinstance(archived, dict) or not isinstance(archived.get("plan_path"), str):
        return "unmet"
    if ref is None:
        return "cannot-verify"
    rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "cat-file", "-e", f"{ref}:{archived['plan_path']}"])
    if rc == -1:
        return "cannot-verify"
    if rc != 0:
        return "unmet"
    rc, text = rctx.run([rctx.git, "-C", str(rctx.root), "show", f"{ref}:{archived['plan_path']}"])
    if rc != 0:
        return "cannot-verify"
    if ck.plan_hash_text(text) != archived.get("plan_sha256"):
        return "unmet"
    major, minor = parse_minor(ck, token)
    version = str(member.get("version"))
    for pattern in ACTIVE_TREES:
        tree = pattern.format(M=major, m=minor)
        rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-tree", "-r", "--name-only", ref, "--", tree])
        if rc != 0:
            return "cannot-verify"
        tracked = [line.strip() for line in out.splitlines() if line.strip()]
        if member_moves(version, tree, tracked, archived.get("from")):
            return "unmet"
    return "met"


# --------------------------------------------------------------------------- minor verdict
#
# `check-minor` and `score-minor`. The verdicts, their precedence, the member gate,
# and every minor-level predicate are owned by the completion contract, "Minor
# verdict"; this section executes them and restates none of them.

MEMBER_BUDGET_SECONDS = 20.0  # each member's own share: the per-plan check's budget
MEMBER_MIN_SECONDS = 1.0  # below this a member is not evaluated and reads cannot-verify
CLOSE_BRANCH = "chore/close-{token}"
_MET = ("met", "deferred", "n/a")


@dataclass
class MemberResult:
    version: str
    status: str = "unmet"  # met | unmet | cannot-verify
    gate: str = "n/a"  # member.gate: met | n/a | unmet | cannot-verify
    lines: list[tuple[str, str]] = field(default_factory=list)
    exhausted: bool = False
    # The member's own share ran out mid-evaluation (WN-28): lookups past it read
    # cannot-verify, which is an unverified answer, not an incomplete member.
    share_exhausted: bool = False


@dataclass
class MinorVerdict:
    line: str
    code: int
    members: list[MemberResult] = field(default_factory=list)
    minor: list[tuple[str, str]] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    record: dict | None = None

    def ids(self) -> list[str]:
        """Every unmet or unverifiable id, member ids prefixed by their version."""
        out: list[str] = []
        for member in self.members:
            if member.exhausted:
                out.append(f"member.{member.version}")
                continue
            if member.gate not in _MET:
                out.append(f"{member.version}:member.gate")
            out.extend(f"{member.version}:{pid}" for pid, status in member.lines if status not in _MET)
        out.extend(pid for pid, status in self.minor if status not in _MET)
        return out

    def met(self) -> int | None:
        # A partial observation cannot establish a comparable progress score.
        if (any(m.exhausted or m.status == "cannot-verify" or m.gate == "cannot-verify"
                or any(status == "cannot-verify" for _, status in m.lines) for m in self.members)
                or any(status == "cannot-verify" for _, status in self.minor)):
            return None
        count = sum(1 for m in self.members for _, status in m.lines if status in _MET)
        count += sum(1 for m in self.members if m.gate in _MET and not m.exhausted)
        return count + sum(1 for _, status in self.minor if status in _MET)


def minor_context(ck: ModuleType, repo: str) -> RepoContext:
    return ck.RepoContext(Path(repo or ".").resolve(), ck.Budget(check_minor_seconds()))


def version_order(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.lstrip("v").split("."))


def _all_members(record: dict) -> list[dict]:
    import check_plan_completion as ck
    return effective_members(ck, record)


def ordered_members(record: dict) -> list[dict]:
    members = [
        m for m in _all_members(record)
        if isinstance(m, dict) and PLAN_TOKEN_RE.match(str(m.get("version")))
    ]
    return sorted(members, key=lambda m: version_order(str(m["version"])))


def _classes(record: dict | None) -> set[str]:
    return {
        str(c.get("class")) for c in ((record or {}).get("approvals") or {}).get("classes") or []
        if isinstance(c, dict)
    }


def _target(record: dict | None) -> str:
    return str(((record or {}).get("approvals") or {}).get("target_branch") or "develop")


def _tag_in(rctx: RepoContext, tag: str, commit: str) -> str:
    """`met` when `commit` contains `tag`; `unmet` when it does not or the tag exists nowhere.

    A tag present on origin but not fetched is `cannot-verify`: fetch tags and ask again.
    """
    rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "rev-parse", "--verify", "-q", f"refs/tags/{tag}^{{commit}}"])
    if rc == -1:
        return "cannot-verify"
    if rc != 0:
        rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-remote", "--tags", "origin", f"refs/tags/{tag}"])
        if rc != 0 or out.strip():
            return "cannot-verify"
        return "unmet"
    rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "merge-base", "--is-ancestor", f"refs/tags/{tag}", commit])
    return "met" if rc == 0 else "unmet" if rc == 1 else "cannot-verify"


def _ancestor(rctx: RepoContext, older: str, newer: str) -> str:
    rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "merge-base", "--is-ancestor", older, newer])
    return "met" if rc == 0 else "unmet" if rc == 1 else "cannot-verify"


def _merge_commit(ck: ModuleType, rctx: RepoContext, repo: str, branch: str) -> tuple[str, str | None]:
    """("merged", oid) | ("not-merged", None) | ("cannot-verify", None) for `branch`'s pull request."""
    data = ck._gh_json(rctx, repo, "pr", "view", branch, "--json", "state,mergeCommit")
    if data is ck.GH_NOT_FOUND:
        return "not-merged", None
    if not isinstance(data, dict):
        return "cannot-verify", None
    if data.get("state") != "MERGED":
        return "not-merged", None
    commit = data.get("mergeCommit")
    oid = commit.get("oid") if isinstance(commit, dict) else None
    return ("merged", str(oid)) if oid else ("cannot-verify", None)


GATE_VIOLATED = "violated"

# A release train defers exactly these predecessor predicates until the one release PR; every
# other predicate (including any added later) stays required for `record member-start`.
TRAIN_DEFERRED_PREDICATES = frozenset({
    "release.tag", "release.github", "release.main", "release.changelog", "release.version-sync",
})


def completion_anchor(ck: ModuleType, rctx: RepoContext, record: dict | None, member: dict, *, _decline_evaluation: tuple | None = None) -> tuple[str, str | None]:
    """A release keeps its tag anchor; a signed decline uses its verified merge."""
    if (member.get("approvals") or {}).get("conditional_outcome") is None:
        tag = str(member.get("tag") or member["version"])
        return ck._tag_status(rctx, tag), "refs/tags/" + tag
    if record is None:
        return "cannot-verify", None
    try:
        ctx = ck.Context(str(rctx.root / member["plan_path"]), rctx.budget)
        if not ck.frozen_plan_holds(ctx, member["plan_sha256"]):
            return "cannot-verify", None
        view = record if record.get("scope") == "member" and record.get("version") == member["version"] else ck.project(record, member["version"])
        if _decline_evaluation is None:
            state, receipt = ck.conditional_status(ctx, view)
        else:
            receipt = (view or {}).get('approvals', {}).get('conditional_outcome')
            proof = _decline_evaluation
            if (not isinstance(proof, tuple) or len(proof) != 4 or proof[0] is not rctx
                    or rctx.budget.remaining() <= 0 or proof[0].version != member['version']
                    or not isinstance(proof[2], str) or not proof[2] or proof[2] != record.get('nonce')
                    or proof[3] != member['plan_sha256'] or receipt is None
                    or proof[1] != hashlib.sha256(ck._canonical(receipt)).hexdigest()):
                return 'cannot-verify', None
            state = 'met'
        return state, receipt["request"]["merge"] if receipt else None
    except (ck.Malformed, OSError, KeyError, TypeError, ObservationUnavailable):
        return "cannot-verify", None


def _previous_merge_in(ck: ModuleType, rctx: RepoContext, repo: str, previous: dict, start: str) -> str:
    """`met` when `start` contains the previous member's merged pull request; else `unmet` or `cannot-verify`."""
    state, merge = _merge_commit(ck, rctx, repo, str(previous.get("source_branch") or ""))
    if state == "cannot-verify":
        return "cannot-verify"
    return _ancestor(rctx, merge, start) if merge else "unmet"


def _previous_in(ck: ModuleType, rctx: RepoContext, repo: str, previous: dict, start: str) -> str:
    """`met` when `start` contains the previous release's tag or its integration merge (a release train)."""
    tag = _tag_in(rctx, str(previous.get("tag") or previous.get("version")), start)
    if tag == "met":
        return "met"
    merged = _previous_merge_in(ck, rctx, repo, previous, start)
    return "met" if merged == "met" else "cannot-verify" if "cannot-verify" in (tag, merged) else "unmet"


def member_gate(ck: ModuleType, rctx: RepoContext, repo: str, previous: dict | None, member: dict,
                record: dict | None = None) -> str:
    """`member.gate` for one member: `met`, `n/a`, `unmet`, `cannot-verify`, or `violated`.

    Every member after the first must have passed `record member-start`: without a
    recorded `start_head` it is `unmet`, never `n/a`, so skipping the gate can never
    reach MINOR COMPLETE. A recorded base must contain the previous member's release
    tag or its integration merge (a release train), and once the member's pull request is merged the base must be an ancestor
    of that merge; either failure is `violated` (the verdict is BLOCKED). The first
    member without a recorded start is `n/a`.
    """
    start = member.get("start_head")
    if not isinstance(start, str) or not start:
        return "n/a" if previous is None else "unmet"
    if previous is not None:
        if (previous.get("approvals") or {}).get("conditional_outcome") is not None:
            state, anchor = completion_anchor(ck, rctx, record, previous)
            tag = _ancestor(rctx, anchor, start) if state == "met" and anchor else state
        else:
            tag = _previous_in(ck, rctx, repo, previous, start)
        if tag != "met":
            return GATE_VIOLATED if tag == "unmet" else tag
    state, merge = _merge_commit(ck, rctx, repo, str(member.get("source_branch") or ""))
    if state == "cannot-verify":
        return "cannot-verify"
    if merge:
        based = _ancestor(rctx, start, merge)
        if based != "met":
            return GATE_VIOLATED if based == "unmet" else based
    return "met"


def new_members(ck: ModuleType, rctx: RepoContext, record: dict, repo: str) -> tuple[str, str | None]:
    """(`members.approved` status, the first version added to the minor after approval)."""
    major, minor = parse_minor(ck, str(record.get("minor")))
    known = {str(m.get("version")) for m in effective_members(ck, record) if isinstance(m, dict)}
    known |= {str(e.get("version")) for e in record.get("excluded") or [] if isinstance(e, dict)}
    try:
        plans = scan_plans(rctx.root, major, minor)
    except MinorMalformed:
        return "cannot-verify", None
    for plan in plans:
        # Decided by the release, never by the Status line: a Status edit is not a release.
        if plan.version in known:
            continue
        state = shipped(ck, rctx, repo, plan.version)
        if state == "met":
            continue
        if state == "cannot-verify":
            return "cannot-verify", None
        return "unmet", plan.version
    return "met", None


def evaluate_member(
    ck: ModuleType, rctx: RepoContext, record: dict, member: dict, plan: Plan, notices: list[str],
) -> MemberResult:
    """One member through `project()` and the per-plan `evaluate`, inside its own budget."""
    version = str(member["version"])
    result = MemberResult(version)
    total = rctx.budget
    if total.remaining() < MEMBER_MIN_SECONDS:
        result.status, result.exhausted = "cannot-verify", True
        notices.append(f"check-minor budget exhausted before {version}")
        return result
    budget = ck.Budget(min(MEMBER_BUDGET_SECONDS, total.remaining()))
    try:
        ctx = ck.Context(str(rctx.root / plan.rel), budget)
    except ck.Malformed:
        if budget.remaining() > 0:
            raise
        result.status, result.exhausted = "cannot-verify", True
        notices.append(f"check-minor budget exhausted in {version}")
        return result
    identity = []
    if member.get("implementation") is not None:
        ctx, status, _retired = _worker_context(ck, rctx, record, member, budget)
        identity = [("implementation.identity", status)]
        if ctx is None or status != "met":
            result.share_exhausted = budget.remaining() <= 0
            result.lines = identity
            result.status = "unmet" if status == "unmet" else "cannot-verify"
            return result
    authority = v415_task_authority(ck, rctx, record, member, plan)
    results, _deferred = ck.evaluate(ctx, ck.project(record, version), task_authority=authority)
    results = identity + results
    if "archive-member" in {c.get("class") for c in member_classes(record, member)}:
        # Only a record carrying the class reports the line, so a record without it
        # prints, scores, and completes exactly as before.
        results.append(("archive.member", archive_member_status(ck, rctx, record, member)))
    notices.extend(f"{version}: {n}" for n in ctx.notices)
    if budget.remaining() <= 0:
        result.share_exhausted = True
        notices.append(
            f"check-minor member budget exhausted in {version}; lookups past it read cannot-verify, "
            "so repeat the check (nothing in the repository changed)"
        )
    result.lines = results
    statuses = {status for _, status in results}
    result.status = "met" if statuses <= set(_MET) else "unmet" if "unmet" in statuses else "cannot-verify"
    return result


def _combine(*statuses: str) -> str:
    if all(s in _MET for s in statuses):
        return "met"
    return "unmet" if "unmet" in statuses else "cannot-verify"


def back_merged(rctx: RepoContext, target: str) -> str:
    """`met` when the live integration branch contains the live `main` tip."""
    rc, out = rctx.run(
        [rctx.git, "-C", str(rctx.root), "ls-remote", "origin", "refs/heads/main", f"refs/heads/{target}"]
    )
    if rc != 0:
        return "cannot-verify"
    tips = {ref: sha for sha, _, ref in (line.partition("\t") for line in out.splitlines())}
    main, integration = tips.get("refs/heads/main"), tips.get(f"refs/heads/{target}")
    if not main or not integration:
        return "cannot-verify"
    rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "merge-base", "--is-ancestor", main, integration])
    return "met" if rc == 0 else "unmet" if rc == 1 else "cannot-verify"


def frozen_unresolved(record: dict, ledgers: list[Ledger]) -> list[tuple[Ledger, GapItem]]:
    """Frozen migratable items that are not resolved in `ledgers`: still open, or migrated."""
    bound, _named = migration_class(record)
    return [
        (ledger, item) for ledger in ledgers for item in ledger.items
        if f"{ledger.token()}#{item.gid}" in bound and item.state != "resolved"
    ]


def close_required(record: dict, ledgers: list[Ledger]) -> bool:
    """The closing pull request is always required: it carries the archive, which every
    minor needs (Definition of Done 2), plus any migrations. `minor.close-pr` is never `n/a`."""
    return True


def close_carries(
    rctx: RepoContext, record: dict, ledgers: list[Ledger], token: str, base: str, merge: str,
) -> tuple[str, str | None]:
    """(status, missing path) for whether the closing merge brought the migrations and the archive.

    No frozen id may still be open on the integration branch. Each ledger holding a
    migrated frozen id must differ between the last member's
    release and the merge, and, when the archive is approved, something under the
    archive tree must too. When only the archive remains, only the archive is required.
    """
    unresolved = frozen_unresolved(record, ledgers)
    still_open = next((f"{ledger.token()}#{item.gid}" for ledger, item in unresolved if item.state == "open"), None)
    if still_open:
        # A merged close that leaves a frozen id open carried neither its fix nor its migration.
        return "unmet", still_open
    required = sorted({ledger.rel for ledger, item in unresolved if item.state == "migrated"})
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "diff", "--name-only", base, merge])
    if rc != 0:
        return "cannot-verify", None
    changed = {line.strip() for line in out.splitlines() if line.strip()}
    for rel in required:
        if rel not in changed:
            return "unmet", rel
    if "archive-minor" in _classes(record):
        prefix = ARCHIVE_TREE.format(M=minor_of(token)[0], m=minor_of(token)[1]) + "/"
        if not any(path.startswith(prefix) for path in changed):
            return "unmet", prefix
    return "met", None


def close_pr_status(
    ck: ModuleType, rctx: RepoContext, record: dict, token: str, repo: str, ledgers: list[Ledger],
    notices: list[str],
) -> str:
    """`minor.close-pr` (completion contract, "Minor verdict").

    The closing pull request merged; its merge commit is on the target branch and
    descends from both the record's `start_head` and the last member's release tag,
    so it was merged after the approval and after the last release; the merge brought
    the migrations and the archive (`close_carries`); its required checks passed; and
    main is back-merged. A branch name alone never satisfies it.
    """
    if not close_required(record, ledgers):
        return "n/a"
    if "minor-close-pr" not in _classes(record):
        notices.append("minor.close-pr needs the minor-close-pr approval")
        return "unmet"
    branch = CLOSE_BRANCH.format(token=token)
    target = _target(record)
    state, merge = _merge_commit(ck, rctx, repo, branch)
    if state != "merged" or not merge:
        return "unmet" if state == "not-merged" else "cannot-verify"
    integration = _integration_ref(rctx, target)
    members = ordered_members(record)
    if integration is None or not members:
        return "cannot-verify"
    anchor_status, last_tag = completion_anchor(ck, rctx, record, members[-1])
    if anchor_status != "met" or not last_tag:
        return anchor_status
    on_target = _ancestor(rctx, merge, integration)
    # BG-18: after a history rewrite the merge is off the target branch, but its
    # faithful twin (the BG-17 rule) landed there.
    if on_target == "unmet" and ck._faithful_twin(rctx, merge, integration):
        on_target = "met"
    checks = [on_target, _ancestor(rctx, str(record.get("start_head") or ""), merge)]
    checks.append(_ancestor(rctx, last_tag, merge))
    if "unmet" in checks:
        notices.append("minor.close-pr merge is not on the target branch after the last release")
    if all(c == "met" for c in checks):
        carried, missing = close_carries(rctx, record, ledgers, token, last_tag, merge)
        if carried == "unmet":
            notices.append(f"minor.close-pr merge does not carry {missing}")
        checks.append(carried)
    start = str(record.get("start_head") or "") or None
    checks += [ck._pr_checks(rctx, repo, branch, target, start), back_merged(rctx, target)]
    return _combine(*checks)


def last_merge_branch(record: dict, token: str, close_status: str) -> str | None:
    if close_status != "n/a":
        return CLOSE_BRANCH.format(token=token)
    members = ordered_members(record)
    return str(members[-1].get("source_branch")) if members else None


def cleanup_minor_status(
    ck: ModuleType, rctx: RepoContext, record: dict, record_path: Path, token: str, repo: str, close_status: str,
) -> str:
    """`cleanup.merged` for a minor: the sealed final-pass receipt postdates the minor's last merge."""
    if "cleanup-merged" not in _classes(record):
        return "unmet"  # the final cleanup pass is part of done, never optional
    branch = last_merge_branch(record, token, close_status)
    if not branch:
        return "cannot-verify"
    data = ck._gh_json(rctx, repo, "pr", "view", branch, "--json", "state,mergeCommit")
    if data is ck.GH_NOT_FOUND:
        return "unmet"
    if not isinstance(data, dict):
        return "cannot-verify"
    if data.get("state") != "MERGED":
        return "unmet"
    commit = data.get("mergeCommit")
    merge = commit.get("oid") if isinstance(commit, dict) else None
    try:
        import cleanup_merged  # a sibling in ~/.nexus-hub/scripts/, imported only when needed
    except ImportError:
        return "cannot-verify"
    return cleanup_merged.receipt_status(
        rctx.root, rctx.git, rctx.run, record_path, record.get("nonce"), merge, _target(record)
    )


def check_minor(ck: ModuleType, rctx: RepoContext, token: str, session: str | None) -> MinorVerdict:
    """Keep unavailable observations distinct from verified integrity conflicts."""
    rctx._minor_blob_cache = {}
    try:
        return _check_minor(ck, rctx, token, session)
    except ObservationUnavailable as exc:
        return MinorVerdict(
            f"INCOMPLETE: {exc}", ck.EXIT_INCOMPLETE, minor=[(str(exc), "cannot-verify")],
            notices=[f"{exc} observation unavailable (command failed or budget exhausted)"],
        )


def _check_minor(ck: ModuleType, rctx: RepoContext, token: str, session: str | None) -> MinorVerdict:
    """The minor verdict (completion contract, "Minor verdict")."""
    parse_minor(ck, token)
    state = load_minor(ck, rctx, token, session, accept_completed=True, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.forced is not None:
        # Tampered, paused, and blocked verdicts print no predicate lines: nothing a
        # member reports can change them, and evaluating every member spends the budget.
        return MinorVerdict(state.forced[0], state.forced[1], notices=state.notices, record=state.record)
    record = state.record
    if record is None:
        return MinorVerdict(
            "INCOMPLETE: record.minor", ck.EXIT_INCOMPLETE, minor=[("record.minor", "unmet")], notices=state.notices
        )
    notices = list(state.notices)
    repo = str(record.get("repo") or hosting_repo(ck, rctx))
    major, minor = parse_minor(ck, token)
    by_version = {p.version: p for p in scan_plans(rctx.root, major, minor)}
    members = ordered_members(record)
    gates: list[str] = []
    previous: dict | None = None
    for member in members:
        gates.append(member_gate(ck, rctx, repo, previous, member, record))
        previous = member
    for member, gate in zip(members, gates):
        if gate == GATE_VIOLATED:
            return MinorVerdict(
                f"BLOCKED: member-gate ({member['version']})", ck.EXIT_BLOCKED, notices=notices, record=record
            )
    approved, added = new_members(ck, rctx, record, repo)
    if added:
        notices.append("a plan added after approval needs a new approval round")
        return MinorVerdict(
            f"BLOCKED: new-member-not-approved ({added})", ck.EXIT_BLOCKED, notices=notices, record=record
        )
    results: list[MemberResult] = []
    for member, gate in zip(members, gates):
        result = evaluate_member(ck, rctx, record, member, by_version[str(member["version"])], notices)
        result.gate = gate
        results.append(result)
    integration = _integration_ref(rctx, _target(record))
    loaded = load_ledgers_at(rctx, integration) if integration else None
    if loaded is None:
        notices.append("gaps.minor integration branch unreadable")
        gaps = close = "cannot-verify"
    else:
        gaps, gap_notices = gaps_minor_status(ck, rctx, token, record, loaded)
        notices.extend(gap_notices)
        close = close_pr_status(ck, rctx, record, token, repo, loaded[0], notices)
    path = record.record_path
    for name, predicate in (("cleanup-merged", "cleanup.merged"), ("archive-minor", "archive.minor")):
        if name not in _classes(record):
            notices.append(f"{predicate} needs the {name} approval")
    lines = [
        ("members.approved", approved),
        ("gaps.minor", gaps),
        ("minor.close-pr", close),
        ("cleanup.merged", cleanup_minor_status(ck, rctx, record, path, token, repo, close)),
        ("archive.minor", archive_minor_status(ck, rctx, token, record)),
    ]
    verdict = MinorVerdict("", ck.EXIT_INCOMPLETE, results, lines, notices, record)
    unmet = verdict.ids()
    if unmet:
        verdict.line = "INCOMPLETE: " + " ".join(unmet)
        return verdict
    head = rctx._git_out("rev-parse", "HEAD") or "-"
    verdict.line, verdict.code = f"MINOR COMPLETE {token} {head} {record.get('nonce', '-')}", ck.EXIT_COMPLETE
    if not record.get("completed"):
        # `completed` is signed: it ends the record's authority (contract, "Schema 2", Validity).
        record["completed"] = {"at": ck._now(), "head": head}
        record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
        ck._write_record(path, record)
    return verdict


DETAIL_SECONDS = 10.0
DETAIL_RECORD_LIMIT = 32
DETAIL_FINDING_LIMIT = 100
DETAIL_TEXT_BYTES = 2 * 1024 * 1024


def _detail_record_changed(path: Path, digest: str) -> bool:
    try:
        with path.open("rb") as handle:
            raw = handle.read(DETAIL_TEXT_BYTES + 1)
        return len(raw) > DETAIL_TEXT_BYTES or hashlib.sha256(raw).hexdigest() != digest
    except OSError:
        return True


def _local_detail(ck: ModuleType, repo: str, token: str, session: str | None, *, checkpoint=None) -> dict:
    """Collect local facts only; no completion evaluator or mutation path is called."""
    parse_minor(ck, token)
    rctx = ck.RepoContext(Path(repo).resolve(), ck.Budget(DETAIL_SECONDS - 0.5))
    result = {"verdict": "INCOMPLETE: record.minor", "exit": ck.EXIT_INCOMPLETE,
              "scanned": 0, "omitted": 0, "incomplete": False, "findings": []}
    direct = rctx.scoped_record_path("minor:" + token)
    store = ck._runs_dir()
    paths = sorted(path for path in store.glob("*.json") if not path.name.endswith(".gate.json"))
    if direct in paths:
        paths.remove(direct)
        paths.insert(0, direct)
    result["omitted"] = max(0, len(paths) - DETAIL_RECORD_LIMIT)
    result["incomplete"] = bool(result["omitted"])
    verified = []
    for path in paths[:DETAIL_RECORD_LIMIT]:
        result["scanned"] += 1
        if path.stat().st_size > DETAIL_TEXT_BYTES:
            result["incomplete"] = True
            result["omitted"] += 1
            if path == direct:
                result["verdict"] = "INCOMPLETE: record.provenance"
            continue
        try:
            record = ck.read_record(rctx, path, max_bytes=DETAIL_TEXT_BYTES)
        except ObservationUnavailable:
            result["incomplete"] = True
            result["omitted"] += 1
            if path == direct:
                result["verdict"] = "INCOMPLETE: record.provenance"
            continue
        raw = getattr(record, "loaded_sha256", None)
        if record is None:
            if path == direct:
                result["verdict"], result["exit"] = ck.TAMPERED
                return result
            continue
        if path != direct and (record.get("minor") != token or record.get("repo", "").lower() != rctx.key_repo):
            continue
        try:
            identity = controller_identity(ck, rctx, record, path)
            own = ck.RepoContext(Path(identity["repo_root"]), rctx.budget)
            if own.key_repo != rctx.key_repo or not _verified(ck, own, token, record):
                raise ck.MinorConflict("record-tampered")
        except ck.MinorConflict as exc:
            if str(exc) == "controller-ownership-unavailable":
                return {**result, "verdict": "INCOMPLETE: detail.controller-unavailable", "incomplete": True}
            if path == direct:
                result["verdict"], result["exit"] = ck.TAMPERED
                return result
            continue
        except (ck.Malformed, OSError):
            return {**result, "verdict": "INCOMPLETE: detail.controller-unavailable", "incomplete": True}
        verified.append((path, raw, record, identity, own))
    if len(verified) != 1:
        if len(verified) > 1:
            result["verdict"], result["exit"] = "BLOCKED: multiple-minor-authorities", ck.EXIT_BLOCKED
        return result
    path, raw, record, identity, own = verified[0]
    result["verdict"] = "INCOMPLETE: detail.local-only"
    if record.get("pause"):
        result["verdict"], result["exit"] = "PAUSED", ck.EXIT_PAUSED
    else:
        blockers = [b for b in record.get("blockers", []) if isinstance(b, dict) and b.get("open")]
        if blockers:
            first = blockers[0]
            category = first.get("category")
            if category not in ck.BLOCKER_CATEGORIES:
                result["verdict"], result["exit"] = ck.TAMPERED
                return result
            version = first.get("version")
            suffix = f" ({version})" if isinstance(version, str) and PLAN_TOKEN_RE.fullmatch(version) else ""
            result["verdict"], result["exit"] = f"BLOCKED: {category}{suffix}", ck.EXIT_BLOCKED
    if result["omitted"]:
        if _detail_record_changed(path, raw):
            return {**result, "verdict": "INCOMPLETE: record.changed", "exit": ck.EXIT_INCOMPLETE}
        if result["exit"] not in (ck.EXIT_BLOCKED, ck.EXIT_PAUSED):
            result["verdict"] = "INCOMPLETE: detail.record-limit"
        return result
    if checkpoint is not None and result["exit"] in (ck.EXIT_BLOCKED, ck.EXIT_PAUSED):
        checkpoint({key: result[key] for key in ("verdict", "exit", "scanned", "omitted")})
    findings = [{"path": identity["repo_root"], "item": "controller", "status": "current" if own.root == rctx.root else "mutation-controller-mismatch"}]
    if session and record.get("session_id") != session:
        findings.append({"path": "", "item": "session", "status": "bound-to-another-session"})
    ledger_paths = {path for pattern in LEDGER_GLOBS for path in own.root.glob(pattern)}
    if any(path.stat().st_size > DETAIL_TEXT_BYTES for path in ledger_paths):
        result["incomplete"] = True
        findings.append({"path": "", "item": "ledgers", "status": "text-limit-unavailable"})
    else:
        ledgers, unreadable = load_ledgers(own.root, max_bytes=DETAIL_TEXT_BYTES)
        result["incomplete"] = result["incomplete"] or bool(unreadable)
        findings.extend({"path": rel, "item": "ledger", "status": "unreadable"} for rel in unreadable)
        bound, named = migration_class(record)
        for ledger in ledgers:
            findings.extend({"path": ledger.rel, "item": "ledger", "status": problem} for problem in ledger.problems)
            for item in ledger.items:
                if item.state == "open":
                    pid = f"v{ledger.minor[0]}.{ledger.minor[1]}#{item.gid}"
                    covered = pid in bound and (not item.sensitive() or pid in named)
                    findings.append({"path": ledger.rel, "item": pid, "status": "migration-covered" if covered else "migration-uncovered"})
    if _detail_record_changed(path, raw):
        return {**result, "verdict": "INCOMPLETE: record.changed", "exit": ck.EXIT_INCOMPLETE,
                "incomplete": True, "findings": []}
    findings.sort(key=lambda item: (item["path"], item["item"], item["status"]))
    result["total_findings"] = len(findings)
    result["display_omitted"] = max(0, len(findings) - DETAIL_FINDING_LIMIT)
    result["findings"] = findings[:DETAIL_FINDING_LIMIT]
    return result


def diagnostic_detail(ck: ModuleType, repo: str, token: str, session: str | None) -> dict:
    """A separate process makes blocking filesystem observations interruptible."""
    import subprocess

    worker = ("import json,sys;sys.path.insert(0,sys.argv[1]);import check_plan_completion as ck;"
              "import completion_minor as cm;print(json.dumps(cm._local_detail(ck,sys.argv[2],sys.argv[3],sys.argv[4] or None,"
              "checkpoint=lambda value: print(json.dumps({'checkpoint':value}),flush=True)),sort_keys=True))")

    def unavailable(partial=None):
        value = {"verdict": "INCOMPLETE: detail.unavailable", "exit": ck.EXIT_INCOMPLETE, "incomplete": True,
                 "scanned": 0, "omitted": 0, "findings": []}
        try:
            text = partial.decode("utf-8") if isinstance(partial, bytes) else partial or ""
            first = text.splitlines()[0]
            observed = json.loads(first)["checkpoint"] if len(first) < 2048 else {}
            verdict, code = observed.get("verdict"), observed.get("exit")
            allowed = (code == ck.EXIT_PAUSED and verdict == "PAUSED") or (
                code == ck.EXIT_BLOCKED and isinstance(verdict, str) and re.fullmatch(
                    r"BLOCKED: (?:" + "|".join(ck.BLOCKER_CATEGORIES) + r")(?: \(v\d+\.\d+\.\d+\))?", verdict))
            if allowed:
                value.update({"verdict": verdict, "exit": code, "forced_state_observed_before_timeout": True})
                for key in ("scanned", "omitted"):
                    if type(observed.get(key)) is int and observed[key] >= 0:
                        value[key] = observed[key]
        except (ValueError, KeyError, IndexError, UnicodeDecodeError, AttributeError):
            # A truncated or malformed checkpoint line is not evidence; keep the timeout-only result.
            pass
        return value

    output = None
    try:
        proc = subprocess.run([sys.executable, "-I", "-c", worker, str(Path(__file__).resolve().parent), str(repo), token, session or ""],  # nexus: console-window-ok hidden via ck.NO_WINDOW
                              capture_output=True, text=True, encoding="utf-8", check=False, timeout=DETAIL_SECONDS, env=ck._env(), **ck.NO_WINDOW)
        output = proc.stdout
        if proc.returncode or len(proc.stdout.encode("utf-8")) > DETAIL_TEXT_BYTES:
            raise ValueError("unavailable diagnostic")
        value = json.loads(proc.stdout.splitlines()[-1])
        if not isinstance(value, dict) or value.get("exit") not in (0, 1, 2, 3, 4):
            raise ValueError("invalid diagnostic")
        return value
    except subprocess.TimeoutExpired as exc:
        return unavailable(exc.stdout)
    except (OSError, ValueError, IndexError):
        return unavailable(output)


def _detail_gaps_status(data: dict) -> str | None:
    """The `gaps.minor` reading of a verified blocked detail, from the findings it already holds.

    Only a verified blocked record with a completed inspection reports one; a capped, incomplete or
    unverified observation reports nothing, so the notice never claims more than the bounded detail saw.
    """
    if not str(data.get("verdict", "")).startswith("BLOCKED") or data.get("incomplete") or "findings" not in data:
        return None
    findings = data["findings"]
    if data.get("display_omitted") or any(f.get("item") in ("ledger", "ledgers") for f in findings):
        return "cannot-verify"
    return "unmet" if any(str(f.get("status", "")).startswith("migration-") for f in findings) else "met"


def render_detail(ck: ModuleType, args: argparse.Namespace, *, status_mode: bool = False) -> int:
    parse_minor(ck, args.minor)
    data = diagnostic_detail(ck, args.repo, args.minor, getattr(args, "session", None))
    print(data["verdict"])
    if getattr(args, "json", False):
        print(json.dumps({"verdict": data["verdict"], "exit": data["exit"], "detail": data}, sort_keys=True))
    else:
        print(f"detail scanned={data.get('scanned', 0)} omitted={data.get('omitted', 0)} incomplete={str(data.get('incomplete', True)).lower()} total_findings={data.get('total_findings', 0)} display_omitted={data.get('display_omitted', 0)}")
        for finding in data.get("findings", []):
            print("detail " + json.dumps(finding, sort_keys=True))
    gaps = _detail_gaps_status(data)
    if gaps:
        print(f"notice: diagnostic gaps.minor {gaps}", file=sys.stderr)
    return ck.EXIT_COMPLETE if status_mode and data["verdict"] == "INCOMPLETE: detail.local-only" else data["exit"]


def _lane_health() -> ModuleType | None:
    """The idle classifier in implement-phase's lane_health.py, or None when it is not installed.

    Reused, never copied: the checker runs from the repository (`scripts/`) or from the
    installed `~/.nexus-hub/scripts/`, and the skill script sits beside either tree.
    """
    import importlib.util

    here = Path(__file__).resolve()
    relative = Path("catalog/skills/workflow/implement-phase/scripts/lane_health.py")
    for candidate in (os.environ.get("NEXUS_LANE_HEALTH"), here.parents[1] / relative,
                      here.parents[1] / "src" / relative,
                      Path.home() / ".claude/skills/implement-phase/scripts/lane_health.py"):
        if not candidate or not Path(candidate).is_file():
            continue
        spec = importlib.util.spec_from_file_location("nexus_lane_health", candidate)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (OSError, SyntaxError, ImportError):
            continue
        if all(hasattr(module, name) for name in ("classify_idle", "light_lanes", "record_versions", "release_tags")):
            return module
    return None


def action_lines(idle: list[dict]) -> list[str]:
    """`ACTION:` lines for idle members: one dispatch line, one decision line per needs-user lane."""
    dispatch = [item["member"] for item in idle if item["kind"] in ("resumable", "unadmitted")]
    lines = [f"ACTION: dispatch-required ({', '.join(dispatch)})"] if dispatch else []
    lines += [f"ACTION: decision-required ({item['member']}: {item['detail']})"
              for item in idle if item["kind"] == "needs-user"]
    return lines


def idle_actions(ck: ModuleType, rctx: RepoContext, token: str, record: dict | None) -> list[str]:
    """Action lines from the shared idle classifier; empty when it is unavailable or nothing is idle."""
    lane_health = _lane_health()
    if lane_health is None or record is None:
        return []
    try:
        path = getattr(record, "record_path", None) or record_file(ck, rctx, token)
        now = dt.datetime.now(dt.timezone.utc)
        tags = lane_health.release_tags(rctx.root)
        queued = lane_health.queued_reasons(record, Path(path)) if hasattr(lane_health, "queued_reasons") else None
        idle = lane_health.classify_idle(lane_health.light_lanes(record, Path(path), now, tags),
                                         lane_health.record_versions(record), tags.__contains__, now,
                                         queued=queued)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ck.MinorConflict):
        return []
    return action_lines(idle)


def cmd_check_minor(ck: ModuleType, args: argparse.Namespace) -> int:
    if getattr(args, "detail", False):
        return render_detail(ck, args)
    rctx = minor_context(ck, args.repo)
    verdict = check_minor(ck, rctx, args.minor, args.session)
    for notice in [*verdict.notices, *rctx.notices]:
        print(f"notice: {notice}", file=sys.stderr)
    ck.mode_notice(verdict.record)
    # Additive: the verdict line, exit code and predicate lines are unchanged; actions come last.
    actions = idle_actions(ck, rctx, args.minor, verdict.record) if verdict.line.startswith("INCOMPLETE") else []
    print(verdict.line)
    if args.json:
        head = rctx._git_out("rev-parse", "HEAD") or None
        body = {
            "verdict": verdict.line,
            "exit": verdict.code,
            # The score from this same run, so a gate never needs a second evaluation.
            "met": verdict.met() if head else None,
            "head": head,
            "members": {
                m.version: {"status": m.status, "gate": m.gate, "predicates": dict(m.lines)} for m in verdict.members
            },
            "minor": dict(verdict.minor),
            "actions": actions,
        }
        print(json.dumps(body, sort_keys=True))
        return verdict.code
    for member in verdict.members:
        print(f"member.{member.version} {member.status}")
        print(f"{member.version}:member.gate {member.gate}")
        for pid, status in member.lines:
            print(f"{member.version}:{pid} {status}")
    for pid, status in verdict.minor:
        print(f"{pid} {status}")
    for line in actions:
        print(line)
    return verdict.code


def score_branch(record: dict | None, verdict: MinorVerdict, token: str) -> str | None:
    """The branch whose latest CI run the score names: the first unfinished member's, else the closing branch."""
    if record is None:
        return None
    by_version = {str(m.get("version")): m for m in ordered_members(record)}
    for member in verdict.members:
        if member.status != "met":
            return str(by_version.get(member.version, {}).get("source_branch") or "") or None
    return CLOSE_BRANCH.format(token=token)


def cmd_score_minor(ck: ModuleType, args: argparse.Namespace) -> int:
    """`<met-count> <head> <latest-ci-run-id|->`, summed over members and the minor-level lines."""
    rctx = minor_context(ck, args.repo)
    verdict = check_minor(ck, rctx, args.minor, args.session)
    head = rctx._git_out("rev-parse", "HEAD")
    met = verdict.met()
    if met is None or not head:
        print("INCOMPLETE: progress.score")
        return ck.EXIT_INCOMPLETE
    record = verdict.record
    branch = score_branch(record, verdict, args.minor)
    run_id = "-"
    if branch and record is not None:
        runs = ck._gh_json(
            rctx, str(record.get("repo") or ""), "run", "list", "--branch", branch, "--limit", "1", "--json", "databaseId"
        )
        if isinstance(runs, list) and runs and isinstance(runs[0], dict) and "databaseId" in runs[0]:
            run_id = str(runs[0]["databaseId"])
    print(f"{met} {head} {run_id}")
    return 0


# --------------------------------------------------------------------------- member gate and blockers


def _ls_remote_tip(rctx: RepoContext, branch: str) -> str | None:
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "ls-remote", "origin", f"refs/heads/{branch}"])
    if rc != 0:
        return None
    tips = (line.partition("\t") for line in out.splitlines())
    return next((sha for sha, _, ref in tips if ref == f"refs/heads/{branch}"), "")


def _gate_refusal(ck: ModuleType, version: str, reason: str) -> int:
    print(f"BLOCKED: member-gate ({version})")
    print(f"reason: {reason}")
    return ck.EXIT_BLOCKED


@minor_writer
def cmd_record_member_start(ck: ModuleType, args: argparse.Namespace) -> int:
    """Pass the member gate and record the member's `start_head`, re-signing the record.

    Refuses (exit 3, `BLOCKED: member-gate (vX.Y.Z)` and a fixed reason) unless the
    predecessor predicates other than cleanup pass, the local `origin/<target>` equals the live
    remote tip (the caller fetched), that tip contains the previous member's release
    tag (main was back-merged), and `--head`, when given, is that tip. Idempotent for
    an unchanged `start_head`; a different one is refused, because moving a member's
    base after it started would hide work done on the stale one.
    """
    rctx = repo_context(ck, args)
    token, version = args.minor, args.member
    parse_minor(ck, token)
    if not PLAN_TOKEN_RE.match(version or ""):
        raise ck.Malformed("--member must be a plan version such as v0.5.2")
    state = load_minor(ck, rctx, token, args.session, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.forced is not None:
        print(state.forced[0])
        return state.forced[1]
    record = state.record
    if record is None:
        for notice in state.notices:
            print(f"notice: {notice}", file=sys.stderr)
        print("no minor run record for this scope and session", file=sys.stderr)
        return ck.EXIT_MALFORMED
    members = ordered_members(record)
    index = next((i for i, m in enumerate(members) if m.get("version") == version), None)
    if index is None:
        raise ck.Malformed(f"{version} is not a member of {token}")
    member = members[index]
    target = _target(record)
    tip = _ls_remote_tip(rctx, target)
    if not tip:
        return _gate_refusal(ck, version, "integration-branch-unreadable")
    if rctx._git_out("rev-parse", "--verify", "-q", f"refs/remotes/origin/{target}") != tip:
        return _gate_refusal(ck, version, "fetch-stale")
    if args.head and rctx._git_out("rev-parse", "--verify", "-q", f"{args.head}^{{commit}}") != tip:
        return _gate_refusal(ck, version, "head-not-integration-tip")
    if index > 0:
        previous = members[index - 1]
        major, minor = parse_minor(ck, token)
        plan = {p.version: p for p in scan_plans(rctx.root, major, minor)}[str(previous["version"])]
        result = evaluate_member(ck, rctx, record, previous, plan, [])
        previous_gate = member_gate(ck, rctx, str(record["repo"]), members[index - 2] if index > 1 else None, previous, record)
        gated = [status for predicate, status in result.lines
                 if not predicate.startswith(("cleanup.", "archive.")) and predicate not in TRAIN_DEFERRED_PREDICATES]
        if previous_gate not in _MET or not result.lines or any(status not in _MET for status in gated):
            # A spent budget only ever yields cannot-verify, so it never explains a verified
            # `unmet` or `violated`: those stay incomplete. The gate is refused either way.
            definite = previous_gate in ("unmet", GATE_VIOLATED) or "unmet" in gated
            if (result.exhausted or result.share_exhausted) and not definite:
                print(
                    f"notice: {previous['version']} could not be fully verified inside its time share; "
                    "repeat `record member-start`, nothing in the repository changed",
                    file=sys.stderr,
                )
                return _gate_refusal(ck, version, f"previous-member-unverified ({previous['version']})")
            return _gate_refusal(ck, version, f"previous-member-incomplete ({previous['version']})")
        if (previous.get("approvals") or {}).get("conditional_outcome") is not None:
            anchor_status, anchor = completion_anchor(ck, rctx, record, previous)
            back_merged_ok = anchor_status == "met" and bool(anchor) and _ancestor(rctx, anchor, tip) == "met"
        else:
            back_merged_ok = _previous_in(ck, rctx, str(record["repo"]), previous, tip) == "met"
        if not back_merged_ok:
            return _gate_refusal(ck, version, "back-merge-missing")
    coordinator_paths = member.get("coordinator_paths", [])
    if getattr(args, "coordinator_claims", None):
        if not member.get("implementation"):
            return _gate_refusal(ck, version, "coordinator-claims-require-implementation")
        try:
            value = json.loads(Path(args.coordinator_claims).read_text(encoding="utf-8"))
            proposed = _coordinator_claims(ck, rctx, record, member, value)
        except (OSError, ValueError, MinorMalformed):
            return _gate_refusal(ck, version, "invalid-coordinator-claims")
        if member.get("start_head") and proposed != coordinator_paths:
            entries = member.get(V415_OUTPUT_PERMISSION, [])
            if (entries and proposed == sorted(coordinator_paths)
                    and all(_v415_output_permission_valid(ck, rctx, record, member, entry) for entry in entries)):
                proposed = coordinator_paths  # Retry the accepted membership without rewriting its ordered prefix.
            else:
                return _gate_refusal(ck, version, "coordinator-claims-already-recorded")
        if _coordinator_conflict(ck, rctx, record, member, proposed, tip):
            return _gate_refusal(ck, version, "coordinator-scope-conflict")
        if ("MANIFEST.sha256" in proposed and not member.get("start_head")
                and member.get("manifest_coordinator_permissions")
                and not _manifest_original_scope(ck, rctx, record, member, base=tip)):
            return _gate_refusal(ck, version, "manifest-permission-original-scope-unverified")
        coordinator_paths = proposed
    if not _v415_output_activation(ck, rctx, record, member, coordinator_paths, tip):
        return _gate_refusal(ck, version, "v415-output-activation-unverified")
    if (member.get(V415_CI_READ_CORRECTION) and not member.get("start_head")
            and not _v415_ci_read_restore(ck, rctx, record, member, tip)):
        return _gate_refusal(ck, version, "v415-ci-read-restore-unverified")
    if (member.get(_READ_CORRECTION_FIELD) and not member.get("start_head")
            and not _read_correction_restore(ck, rctx, record, member, tip)):
        return _gate_refusal(ck, version, "read-correction-restore-unverified")
    if member.get("implementation") is not None:
        candidate = {**member, "start_head": tip, "coordinator_paths": coordinator_paths}
        worker, status, _ = _worker_context(ck, rctx, record, candidate, rctx.budget, base=tip, canonical_merged=False)
        if worker is None or status != "met":
            return _gate_refusal(ck, version, "implementation-worktree-unverified")
    existing = member.get("start_head")
    if existing:
        if existing == tip:
            print(f"STARTED {version} start_head={tip}")
            return 0
        return _gate_refusal(ck, version, "already-started")
    member["start_head"] = tip
    member["started"] = ck._now()
    if coordinator_paths:
        member["coordinator_paths"] = coordinator_paths
    # `members` is signed, so the gate's write is a signed update, never an unsigned edit.
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["minor_execution_activation"] = {"member": version, "role": "coordinator", "record_sha256": active["expected"]}
    if member.get(V415_OUTPUT_PERMISSION):
        active["v415_output_activation"] = {"member": version, "head": tip,
                                             "paths": coordinator_paths, "record_sha256": active["expected"]}
    if member.get(V415_CI_READ_CORRECTION):
        active["v415_ci_read_restore"] = {"member": version, "head": tip, "record_sha256": active["expected"]}
    if member.get(_READ_CORRECTION_FIELD):
        active["read_correction_restore"] = {"member": version, "head": tip, "record_sha256": active["expected"]}
    try:
        ck._write_record(record_file(ck, rctx, token), record)
    finally:
        active.pop("v415_output_activation", None)
        active.pop("v415_ci_read_restore", None)
        active.pop("read_correction_restore", None)
        active.pop("minor_execution_activation", None)
    print(f"STARTED {version} start_head={tip}")
    return 0


# --------------------------------------------------------------------------- parallel implementation admission


def _common_dir(rctx: RepoContext, root: Path) -> str:
    rc, out = rctx.run([rctx.git, "-C", str(root), "rev-parse", "--git-common-dir"])
    if rc == -1:
        raise ObservationUnavailable("controller.ownership")
    if rc or not out.strip():
        return ""
    path = Path(out.strip())
    return str((path if path.is_absolute() else root / path).resolve())


def _controller_valid(rctx: RepoContext, record: dict) -> bool:
    binding = record.get("implementation_controller")
    if binding is None:
        return True  # Existing minor records keep their original signature and behavior.
    return (
        isinstance(binding, dict)
        and binding.get("repo_root") == str(rctx.root)
        and binding.get("git_common_dir") == _common_dir(rctx, rctx.root)
    )


def _literal_path(root: Path, value: object) -> str:
    """Canonical literal claims; directory claims have an explicit trailing slash."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise MinorMalformed("invalid-implementation-path")
    if "\\" in value or any(c in value for c in ":*?[]") or any(ord(c) < 32 for c in value):
        raise MinorMalformed("invalid-implementation-path")
    parts = value.rstrip("/").split("/")
    if value != "/".join(parts) + ("/" if value.endswith("/") else ""):
        raise MinorMalformed("invalid-implementation-path")
    if any(not p or p in (".", "..") or p.endswith((".", " ")) for p in parts):
        raise MinorMalformed("invalid-implementation-path")
    reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
    if any(p.split(".")[0].casefold() in reserved or p.casefold() == ".git" for p in parts):
        raise MinorMalformed("invalid-implementation-path")
    path = root
    for part in parts:
        if path.is_dir():
            aliases = [p.name for p in path.iterdir() if p.name.casefold() == part.casefold()]
            if aliases and part not in aliases:
                raise MinorMalformed("implementation-path-alias")
        path = path / part
        if path.is_symlink() or path.resolve() != path.absolute():
            raise MinorMalformed("implementation-path-alias")
    if path.is_dir() != value.endswith("/") and path.exists():
        raise MinorMalformed("implementation-path-kind")
    return value


def _overlap(left: str, right: str) -> bool:
    a, b = left.casefold(), right.casefold()
    return a.rstrip("/") == b.rstrip("/") or (a.endswith("/") and b.startswith(a)) or (b.endswith("/") and a.startswith(b))


def _coordinator_paths(rctx: RepoContext, token: str, tracked: list[str] | None = None) -> list[str]:
    major, minor = (int(p) for p in token[1:].split("."))
    fixed = [".nexus-hub/", "docs/todos.md", "CHANGELOG.md", "RELEASE_NOTES.md", "DEVLOG.md",
             "VERSION", "version.txt", "package.json", "package-lock.json", "pyproject.toml", ".bumpversion.cfg",
             "README.md", "AGENTS.md", "CLAUDE.md", "docs/README.md", "docs/DEVLOG.md",
             "data/skills.json", "data/SKILL_INDEX.md", "data/marketplace.json", "data/bundles.json",
             ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json"]
    fixed += ledger_rels(major, minor)
    if tracked is None:
        tracked = rctx._git_out("ls-files", "-z").split("\0")
    return fixed + [p for p in tracked if p and _coordinator_name(p)]


def _coordinator_name(path: str) -> bool:
    name = path.rstrip("/").rsplit("/", 1)[-1].casefold()
    return "known-gaps" in name or name in {"changelog.md", "release_notes.md", "release-notes.md", "version", "version.txt"}



def _sensitive_name(path: str) -> bool:
    parts = path.casefold().rstrip("/").split("/")
    name = parts[-1]
    return (
        any(p in {"secrets", "credentials", ".ssh", ".aws", ".azure"} for p in parts)
        or name == ".env" or name.startswith(".env.")
        or name in {"id_rsa", "id_ed25519", "secrets.json", "credentials.json"}
        or (path.casefold().startswith("configs/") and any(p in name for p in ("permission", "secret", "credential")))
    )


def _sensitive_write(rctx: RepoContext, path: str, tracked: list[str] | None = None) -> bool:
    protected = [".github/", "configs/permissions/", ".nexus-hub/", ".pre-commit-config.yaml",
                 ".gitlab-ci.yml", "Jenkinsfile", "azure-pipelines.yml", "catalog/hooks/settings.json"]
    if tracked is None:
        tracked = rctx._git_out("ls-files", "-z").split("\0")
    return _sensitive_name(path) or any(_overlap(path, p) for p in [*protected, *(p for p in tracked if p and _sensitive_name(p))])


def _claims(rctx: RepoContext, token: str, root: Path, value: object, *, ck: ModuleType | None = None, record: dict | None = None, member: dict | None = None, for_admission: bool = False) -> dict:
    if not isinstance(value, dict) or set(value) != {"depends_on", "read_paths", "write_paths"}:
        raise MinorMalformed("invalid-implementation-claims")
    result = {}
    for key in ("depends_on", "read_paths", "write_paths"):
        paths = value[key]
        if not isinstance(paths, list) or any(not isinstance(p, str) for p in paths):
            raise MinorMalformed("invalid-implementation-claims")
        if len({p.casefold() for p in paths}) != len(paths):
            raise MinorMalformed("duplicate-implementation-claim")
        result[key] = sorted(paths) if key == "depends_on" else sorted(_literal_path(root, p) for p in paths)
    if not result["write_paths"]:
        raise MinorMalformed("empty-implementation-write-scope")
    tracked = rctx._git_out("ls-files", "-z").split("\0")
    if any(_sensitive_write(rctx, p, tracked) and not _execution_path_allowed(ck, record, member, p, role="implementation", admission=for_admission) for p in result["write_paths"]):
        raise MinorMalformed("sensitive-implementation-path")
    if ck is not None and record is not None and member is not None:
        for entry in effective_execution_history(ck, record):
            page = entry["page"]
            if (page["member"] == member["version"] and page["role"] == "implementation"
                    and page["worker_identity"]["worktree"] != str(root)):
                raise MinorMalformed("minor-execution-worker-identity-changed")
    protected = _coordinator_paths(rctx, token, tracked)
    if any(_coordinator_name(p) or any(_overlap(p, q) for q in protected) for p in result["write_paths"]):
        raise MinorMalformed("coordinator-owned-path")
    return result


def _implementation_paths(ctx: RepoContext, member: dict, base: str | None = None, *, record: dict | None = None, ck: ModuleType | None = None, admission: bool = False) -> str:
    implementation = member["implementation"]
    if (ck is not None and record is not None
            and any(entry["page"]["member"] == member.get("version") for entry in execution_permission_history(ck, record))
            and not v415_index_flags_visible(ctx)):
        return "cannot-verify"
    start = base or member.get("start_head") or implementation["base_head"]
    if not base:
        integration = _integration_ref(ctx, str(member.get("target_branch") or "develop"))
        if integration:
            refreshed = ctx._git_out("merge-base", "HEAD", integration)
            if refreshed and _ancestor(ctx, implementation["base_head"], refreshed) == "met" and (
                not member.get("start_head") or _ancestor(ctx, member["start_head"], refreshed) == "met"
            ):
                start = refreshed
    if _ancestor(ctx, start, "HEAD") != "met":
        return "cannot-verify"
    paths = set()
    for args in (("diff", "--name-only", "--no-renames", "-z", start, "HEAD", "--"),
                 ("diff", "--name-only", "--no-renames", "-z", "HEAD", "--"),
                 ("diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD", "--"),
                 ("ls-files", "--others", "--exclude-standard", "-z")):
        rc, out = ctx.run([ctx.git, "-C", str(ctx.root), *args])
        if rc:
            return "cannot-verify"
        paths.update(p for p in out.split("\0") if p)
    writes = [*implementation["write_paths"], *(member.get("coordinator_paths", []) if member.get("start_head") else []),
              *_permitted_implementation_writes(ck, record, member)]
    try:
        checkpoints, prospective = _checkpoint_effective(ck, ctx, record, member, start, "HEAD")
        writes.extend(prospective)
        for path in paths:
            if path in checkpoints:
                continue
            _literal_path(ctx.root, path + "/" if (ctx.root / path).is_dir() else path)
            permitted = _member_write_permitted(ck, record, member, path, admission=admission)
            if (_sensitive_write(ctx, path, []) and not permitted) or (_coordinator_name(path) and path not in member.get("coordinator_paths", [])):
                return "unmet"
            if path == _EXECUTION_REGISTRY and not _execution_registration_audit(ck, ctx, record, member, start):
                return "unmet"
            if not any(_overlap(path, claim) for claim in writes):
                return "unmet"
    except (MinorMalformed, OSError, ValueError):
        return "cannot-verify"
    return "met"



def archive_entries(archived: object) -> dict[str, str | None] | None:
    """Path -> the blob id a signed member archive's commit leaves there (None: deleted), or None.

    Each signed `moved` entry is `[old, new, new-side blob id]`; a repaired file that did
    not move is `[path, path, blob]`. An entry without its blob id cannot be verified.
    """
    pairs = archived.get("moved") if isinstance(archived, dict) else None
    if not isinstance(pairs, list) or not pairs:
        return None
    entries: dict[str, str | None] = {}
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 3 or not all(isinstance(p, str) and p for p in pair):
            return None
        old, new, blob = pair
        entries[new] = blob
        if old != new:
            entries.setdefault(old, None)
    return entries


def _archive_sources(record: dict | None) -> list[dict]:
    members = _all_members(record) if record and isinstance(record.get("members"), list) else (record or {}).get("member_archives") or []
    return [m for m in members if isinstance(m, dict)]


def _archive_items(record: dict | None, exclude: str | None = None) -> list[tuple[str, dict[str, str | None], str]]:
    """(version, entries, signed archived plan path) of every verifiable signed member archive."""
    items = []
    for member in _archive_sources(record):
        archived = member.get("archived")
        entries = archive_entries(archived)
        if entries is not None and member.get("version") != exclude:
            items.append((str(member.get("version")), entries, str(archived.get("plan_path") or "")))
    return items


def signed_archives(record: dict | None, exclude: str | None = None) -> list[dict[str, str | None]]:
    """The verifiable signed member archives of a record (its `members`) or of a member view
    (its `member_archives`), except `exclude`'s."""
    return [entries for _version, entries, _plan in _archive_items(record, exclude)]


def close_commits(record: dict | None) -> set[str]:
    """Every signed `archived.close_commit` (the minor close's archive commit) of a record or view."""
    commits = set()
    for member in [*_archive_sources(record), record or {}]:
        archived = member.get("archived")
        if isinstance(archived, dict) and isinstance(archived.get("close_commit"), str) and archived["close_commit"]:
            commits.add(archived["close_commit"])
    return commits


def archive_active(record: dict | None) -> bool:
    """True when any member of the record (or view) carries a signed `archived` identity."""
    return (any(isinstance(m.get("archived"), dict) for m in _archive_sources(record))
            or isinstance((record or {}).get("archived"), dict))


def _memo(rctx: RepoContext, name: str) -> dict:
    return rctx.__dict__.setdefault(name, {})


def commit_changes(rctx: RepoContext, span: str, *, first_parent: bool = False) -> list[tuple[str, int, frozenset[str]]] | None:
    """(commit, parent count, changed paths without rename detection) for every commit in `span`.

    With `first_parent`, only the first-parent chain, each merge listing what it changed
    against its first parent. Read with `-z`, so no path is ever C-quoted. Memoized on
    the context, so one evaluation shares one log.
    """
    cache = _memo(rctx, "_commit_changes")
    key = (span, first_parent)
    if key not in cache:
        extra = ["--first-parent", "--diff-merges=first-parent"] if first_parent else []
        rc, out = rctx.run([rctx.git, "-c", "core.quotePath=false", "-C", str(rctx.root), "log", *extra,
                            "--no-renames", "--name-only", "-z", "--format=@@%H %P", span, "--"])
        found: list[tuple[list[str], set[str]]] = []  # ([commit, parents...], changed paths)
        for token in out.split("\0") if rc == 0 else []:
            token = token.lstrip("\n")
            if token.startswith("@@"):
                found.append((token[2:].split(), set()))
            elif token and found:
                found[-1][1].add(token)
        cache[key] = None if rc != 0 else [(ids[0], len(ids) - 1, frozenset(p)) for ids, p in found if ids]
    return cache[key]


def raw_changes(rctx: RepoContext, *revs: str) -> dict[str, str] | None:
    """Path -> new blob id (all zeros when deleted) of one commit against its parent, or of `old new`."""
    cache = _memo(rctx, "_raw_changes")
    if revs not in cache:
        rc, out = rctx.run([rctx.git, "-c", "core.quotePath=false", "-C", str(rctx.root), "diff-tree",
                            "--no-commit-id", "--raw", "-r", "--no-renames", "-z", *revs])
        fields = out.split("\0") if rc == 0 else []
        changes: dict[str, str] = {}
        for index in range(0, len(fields) - 1, 2):
            meta, path = fields[index].split(), fields[index + 1]
            if len(meta) >= 5 and path:
                changes[path] = meta[3]
        cache[revs] = changes if rc == 0 else None
    return cache[revs]


def _content_ok(blob: str, expected: str | None) -> bool:
    return (expected is None and set(blob) == {"0"}) or (expected is not None and blob == expected)


def _archive_match(rctx: RepoContext, sha: str, parents: int, archives: list[dict[str, str | None]]) -> int | None:
    """The index of the signed archive `sha` carries exactly, file for file and blob for blob, or None."""
    if parents != 1 or not archives:
        return None
    raw = raw_changes(rctx, sha)
    if not raw:
        return None
    for index, entries in enumerate(archives):
        if set(raw) == set(entries) and all(_content_ok(raw[p], entries[p]) for p in raw):
            return index
    return None


def is_archive_commit(rctx: RepoContext, sha: str, parents: int, archives: list[dict[str, str | None]]) -> bool:
    """A verified member-archive commit: one parent, and exactly the paths and blob ids one signed
    archive names (each moved file at its signed new-side blob, each old path deleted).

    Recognized by content, never by name or message, so a commit that touches the same
    files with other content, or a signed identity whose commit never landed (a crash
    between signing and committing), is never one.
    """
    return _archive_match(rctx, sha, parents, archives) is not None


def _merge_sides(rctx: RepoContext, sha: str, parents: int) -> list[tuple[str, int, frozenset[str]]] | None:
    """Every commit a merge brings beside its first parent (all its other parents), or None."""
    side: list[tuple[str, int, frozenset[str]]] = []
    for index in range(2, parents + 1):
        found = commit_changes(rctx, f"{sha}^1..{sha}^{index}")
        if found is None:
            return None
        side += found
    return side


def merge_status(rctx: RepoContext, sha: str, parents: int, archives: list[dict[str, str | None]]) -> str:
    """`archive`, `uncertain`, or `other` for one commit read as a merge carrying member archives.

    `other`: some commit its other parents bring is not a verified archive commit, so it is
    judged like any merge. When they all are: `archive` when the merge adds nothing of its
    own (every changed blob is one those commits wrote, or, for a two-parent merge, its tree
    equals the clean automatic merge `git merge-tree --write-tree`, which covers an archive
    merged after a concurrent edit to a repaired shared file); otherwise `uncertain`
    (a different tree, a conflict, merge-tree unavailable, or an octopus merge), so a task
    line on the archive's signed paths reads cannot-verify and never counts the merge.
    """
    if parents < 2 or not archives:
        return "other"
    cache = _memo(rctx, "_merge_status")
    key = (sha, json.dumps(archives, sort_keys=True))
    if key in cache:
        return cache[key]
    side = _merge_sides(rctx, sha, parents)
    status = "other"
    if side and all(is_archive_commit(rctx, c, p, archives) for c, p, _changed in side):
        written: dict[str, set[str]] = {}
        for commit, _parents, _changed in side:
            for path, blob in (raw_changes(rctx, commit) or {}).items():
                written.setdefault(path, set()).add(blob)
        raw = raw_changes(rctx, f"{sha}^1", sha)
        status = "uncertain"
        if raw and all(blob in written.get(path, set()) for path, blob in raw.items()):
            status = "archive"
        elif parents == 2:
            # Writes the merged objects to the object store and may run configured merge drivers.
            rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "merge-tree", "--write-tree", f"{sha}^1", f"{sha}^2"])
            tree = out.splitlines()[0].strip() if rc == 0 and out.strip() else ""
            if rc == 0 and tree and tree == rctx._git_out("rev-parse", f"{sha}^{{tree}}"):
                status = "archive"
    cache[key] = status
    return status


def is_archive_merge(rctx: RepoContext, sha: str, parents: int, archives: list[dict[str, str | None]]) -> bool:
    """A verified archive merge (see `merge_status`)."""
    return merge_status(rctx, sha, parents, archives) == "archive"


@dataclass
class Landing:
    """How the signed archives landed in the history a ref reaches (contract, "Member archive").

    `excluded`: commits no task line may count (verified archive commits and merges, and the
    signed close commits). `uncertain`: (commit or None, paths) whose archive could not be
    verified, so a task line on those paths is `cannot-verify`: a merge merge-tree could not
    judge, or a signed archive whose plan sits in the tree with no verified commit reachable
    (amended, rebased, squash-merged, or rewritten by a hook). `verified`: versions whose
    archive commit is reachable.
    """

    excluded: set[str] = field(default_factory=set)
    uncertain: list[tuple[str | None, frozenset[str]]] = field(default_factory=list)
    verified: set[str] = field(default_factory=set)


_LANDINGS: dict[tuple, Landing | None] = {}  # one per repository, span, and signed archive set


def archive_landing(rctx: RepoContext, record: dict | None, ref: str = "HEAD") -> Landing | None:
    """The `Landing` of the record's signed archives in `<minor start>..<ref>`, or None when git cannot answer.

    Computed once per repository, span, and signed archive set for the whole process, so
    every task line and every member of one verdict share it.
    """
    items = _archive_items(record)
    closes = close_commits(record)
    if not items:
        return Landing(excluded=set(closes))
    base = str((record or {}).get("minor_start_head") or (record or {}).get("start_head") or "")
    head = rctx._git_out("rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    if not base or not head:
        return None
    key = (str(rctx.root), base, head, json.dumps([items, sorted(closes)], sort_keys=True))
    if key in _LANDINGS:
        return _LANDINGS[key]
    commits = commit_changes(rctx, f"{base}..{head}")
    landing: Landing | None = None
    if commits is not None:
        archives = [entries for _version, entries, _plan in items]
        keys = [frozenset(entries) for entries in archives]
        landing = Landing(excluded=set(closes))
        for sha, parents, changed in commits:
            if parents == 1 and changed in keys:
                index = _archive_match(rctx, sha, parents, archives)
                if index is not None:
                    landing.excluded.add(sha)
                    landing.verified.add(items[index][0])
            elif parents >= 2:
                status = merge_status(rctx, sha, parents, archives)
                if status == "archive":
                    landing.excluded.add(sha)
                elif status == "uncertain":
                    side = _merge_sides(rctx, sha, parents) or []
                    landing.uncertain.append((sha, frozenset(p for _c, _n, changed in side for p in changed)))
        for version, entries, plan in items:
            if version in landing.verified:
                continue
            rc, _ = rctx.run([rctx.git, "-C", str(rctx.root), "cat-file", "-e", f"{head}:{plan}"])
            if rc == -1:
                landing = None
                break
            if plan and rc == 0:  # the archive landed, but no verified commit carries it
                landing.uncertain.append((None, frozenset(entries)))
    if landing is None or rctx.budget.remaining() <= 0:
        # A git call that did not run (rc -1, the budget spent) may have misread a commit:
        # never trust or cache that landing.
        return None
    _LANDINGS[key] = landing
    return landing


def excluded_commits(rctx: RepoContext, record: dict | None, span: str) -> set[str] | None:
    """Every commit a task line must never count (see `Landing`); `span` is kept for callers."""
    landing = archive_landing(rctx, record)
    return None if landing is None else landing.excluded


def spec_matches(spec: str, path: str) -> bool:
    """Git's default pathspec meaning: the path itself, a folder prefix, or an fnmatch glob."""
    bare = spec.rstrip("/")
    if path == bare or path.startswith(bare + "/"):
        return True
    return any(c in spec for c in "*?[") and fnmatch.fnmatchcase(path, spec)


def uncertain_for(landing: Landing, specs: list[str], shas: set[str]) -> bool:
    """True when a task line on `specs` touches an archive the history could not verify."""
    for commit, paths in landing.uncertain:
        if commit is not None and commit not in shas:
            continue
        if any(spec_matches(spec, path) for spec in specs for path in paths):
            return True
    return False


def _archive_only_paths(rctx: RepoContext, record: dict | None, member: dict, base: str, merge: str) -> set[str] | None:
    """Paths that only another member's verified archive commits changed in `base..merge`.

    The span's first-parent chain is walked, a merge read against its first parent and
    counted as archive work only when it is a verified archive merge, so an archive that
    landed through a merge commit is recognized. A path some other commit also touched
    is never left out, so a later member that writes a coordinator file or a moved path
    is audited as usual.
    """
    archives = signed_archives(record, str(member.get("version")))
    if not archives:
        return set()
    commits = commit_changes(rctx, f"{base}..{merge}", first_parent=True)
    if commits is None:
        return None
    touched: dict[str, bool] = {}
    for sha, parents, changed in commits:
        archive = (is_archive_commit(rctx, sha, parents, archives) if parents == 1
                   else is_archive_merge(rctx, sha, parents, archives))
        for path in changed:
            touched[path] = touched.get(path, True) and archive
    return {path for path, only in touched.items() if only}


def _historical_claim_status(rctx: RepoContext, member: dict, merge: str, record: dict | None = None,
                             ck: ModuleType | None = None) -> str:
    """Audit the actual merged contribution before releasing a reservation.

    A two-parent merge is compared to its integration parent, including merge
    resolution edits. Single-parent histories conservatively retain the whole
    publication span because a squash and a multi-commit fast-forward cannot be
    distinguished reliably from the last commit alone. In such a span, a path that only
    other members' verified archive commits changed is the coordinator's, not this
    member's, so it is left out (completion contract, "Member archive"); a two-parent
    merge already excludes those commits through its integration parent.
    """
    supplements = _historical_scope_paths(ck, rctx, record, member, merge)
    if supplements is None:
        return "cannot-verify"
    implementation = member.get("implementation")
    if not isinstance(implementation, dict):
        return "met"
    start = member.get("start_head") or implementation.get("base_head")
    if not isinstance(start, str) or _ancestor(rctx, start, merge) != "met":
        return "cannot-verify"
    parents = rctx._git_out("rev-list", "--parents", "-n", "1", merge).split()
    if not parents:
        return "cannot-verify"
    base = start
    if len(parents) == 3:
        if any(_ancestor(rctx, start, parent) != "met" for parent in parents[1:]):
            return "cannot-verify"
        base = parents[1]
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "diff", "--name-only", "--no-renames", "-z", base, merge, "--"])
    if rc:
        return "cannot-verify"
    try:
        writes = [*implementation["write_paths"], *(member.get("coordinator_paths", []) if member.get("start_head") else []),
                  *_permitted_implementation_writes(ck, record, member)]
        if any(not isinstance(p, str) for p in writes):
            return "cannot-verify"
        archived = _archive_only_paths(rctx, record, member, base, merge) if len(parents) == 2 else set()
        if archived is None:
            return "cannot-verify"
        checkpoints, prospective = _checkpoint_effective(ck, rctx, record, member, base, merge)
        writes.extend(prospective)
        for path in (p for p in out.split("\0") if p and p not in archived):
            if path in checkpoints:
                continue
            _literal_path(rctx.root, path + "/" if (rctx.root / path).is_dir() else path)
            permitted = _member_write_permitted(ck, record, member, path)
            if (_sensitive_write(rctx, path, []) and not permitted) or (_coordinator_name(path) and path not in member.get("coordinator_paths", []) and path not in supplements):
                return "unmet"
            if path == _EXECUTION_REGISTRY and not _execution_registration_audit(ck, rctx, record, member, base, merge):
                return "unmet"
            if path not in supplements and not any(_overlap(path, claim) for claim in writes):
                return "unmet"
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed):
        return "cannot-verify"
    return "met"


def _merged_on_base(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, base: str) -> bool:
    state, merge = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
    return (state == "merged" and bool(merge) and _ancestor(rctx, str(merge), base) == "met"
            and _historical_claim_status(rctx, member, str(merge), record, ck) == "met")


def _worker_context(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, budget: object,
                    *, base: str | None = None, canonical_merged: bool = True, admission: bool = False) -> tuple[object | None, str, bool]:
    """Validate live identity before using a worker; merged evidence lives on the controller."""
    implementation = member.get("implementation")
    if not isinstance(implementation, dict) or not _controller_valid(rctx, record):
        return None, "cannot-verify", False
    try:
        required = {"base_head", "worktree", "branch", "depends_on", "read_paths", "write_paths", "started"}
        if set(implementation) != required or implementation["branch"] != member["source_branch"]:
            return None, "cannot-verify", False
        frozen_base = implementation["base_head"]
        if not isinstance(frozen_base, str) or not re.fullmatch(r"[0-9a-f]{40,64}", frozen_base):
            return None, "cannot-verify", False
        integration = _integration_ref(rctx, _target(record))
        merge_status, merge = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
        if canonical_merged and integration and merge_status == "merged" and merge and _ancestor(rctx, merge, integration) == "met":
            historical = _historical_claim_status(rctx, member, merge, record, ck)
            if historical != "met":
                return None, historical, True
            if _ancestor(rctx, merge, "HEAD") != "met":
                return None, "cannot-verify", True
            plans = scan_plans(rctx.root, *parse_minor(ck, str(record["minor"])))
            plan = next((p for p in plans if p.version == member["version"]), None)
            if plan is None or not member_identity_verified(ck, rctx, member, plan):
                return None, "cannot-verify", True
            return ck.Context(str(rctx.root / plan.rel), budget), "met", True
        raw = Path(implementation["worktree"])
        root = raw.resolve()
        if not raw.is_absolute() or raw != root or root == rctx.root or not root.is_dir():
            return None, "cannot-verify", False
        if any(p.is_symlink() for p in [raw, *raw.parents]):
            return None, "cannot-verify", False
        if _common_dir(rctx, root) != _common_dir(rctx, rctx.root):
            return None, "cannot-verify", False
        rc, listing = rctx.run([rctx.git, "-C", str(rctx.root), "worktree", "list", "--porcelain", "-z"])
        registered = [block.split("\0")[0][9:] for block in listing.split("\0\0") if block.startswith("worktree ")]
        if rc or str(root).replace("\\", "/").casefold() not in {p.replace("\\", "/").casefold() for p in registered}:
            return None, "cannot-verify", False
        rc, branch = rctx.run([rctx.git, "-C", str(root), "symbolic-ref", "--quiet", "--short", "HEAD"])
        if rc or branch.strip() != member["source_branch"]:
            return None, "cannot-verify", False
        claims = {key: implementation[key] for key in ("depends_on", "read_paths", "write_paths")}
        if _claims(rctx, str(record["minor"]), root, claims, ck=ck, record=record, member=member, for_admission=admission) != claims:
            return None, "cannot-verify", False
        plans = scan_plans(root, *parse_minor(ck, str(record["minor"])))
        plan = next((p for p in plans if p.version == member["version"]), None)
        if plan is None or not member_identity_ok(ck, member, plan):
            return None, "cannot-verify", False
        ctx = ck.Context(str(root / plan.rel), budget)
        if _ancestor(ctx, str(record["start_head"]), frozen_base) != "met":
            return None, "cannot-verify", False
        status = _implementation_paths(ctx, member, base, record=record, ck=ck, admission=admission)
        return ctx, status, False
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, ck.Malformed):
        return None, "cannot-verify", False


def _dependencies(ck: ModuleType, rctx: RepoContext, record: dict, version: str, claims: dict, base: str) -> str | None:
    members = {str(m["version"]): m for m in ordered_members(record)}
    graph = {v: (m.get("implementation") or {}).get("depends_on", []) for v, m in members.items()}
    graph[version] = claims["depends_on"]
    for owner, dependencies in graph.items():
        if not isinstance(dependencies, list) or any(not isinstance(d, str) or d not in members or d == owner for d in dependencies):
            return "invalid-implementation-dependency"
    active, done = set(), set()

    def visit(node: str) -> bool:
        if node in active:
            return False
        if node in done:
            return True
        active.add(node)
        if not all(visit(d) for d in graph[node]):
            return False
        active.remove(node)
        done.add(node)
        return True

    if not all(visit(v) for v in graph):
        return "cyclic-implementation-dependency"
    if any(not _merged_on_base(ck, rctx, record, members[d], base) for d in claims["depends_on"]):
        return "implementation-dependency-unmerged"
    return None



def _coordinator_claims(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, value: object) -> list[str]:
    """Explicit publication-only file claims; never a broader worker grant."""
    if not isinstance(value, dict) or set(value) != {"write_paths"} or not isinstance(value["write_paths"], list):
        raise MinorMalformed("invalid-coordinator-claims")
    paths = sorted(_literal_path(rctx.root, p) for p in value["write_paths"])
    if len({p.casefold() for p in paths}) != len(paths) or any(p.endswith("/") for p in paths):
        raise MinorMalformed("invalid-coordinator-claims")
    plans = scan_plans(rctx.root, *parse_minor(ck, str(record["minor"])))
    plan = next(p for p in plans if p.version == member["version"])
    protected = _coordinator_paths(rctx, str(record["minor"]))
    for path in paths:
        lower = path.casefold()
        if (_sensitive_write(rctx, path) and not _execution_path_allowed(ck, record, member, path, role="coordinator", admission=True)) or lower.startswith("catalog/hooks/"):
            raise MinorMalformed("coordinator-sensitive-path")
        entries = member.get("manifest_coordinator_permissions", [])
        permitted_manifest = (path == "MANIFEST.sha256" and isinstance(entries, list) and len(entries) == 1
                              and _manifest_permission_valid(ck, rctx, record, member, entries[0]))
        v415_entries = member.get(V415_OUTPUT_PERMISSION, [])
        permitted_output = (isinstance(v415_entries, list) and any(
            _v415_output_permission_valid(ck, rctx, record, member, entry) and path in entry["page"]["write_paths"]
            for entry in v415_entries))
        if (path not in protected and not _coordinator_name(path) and not permitted_manifest and not permitted_output
                and not re.search(r"(?<![A-Za-z0-9_./-])" + re.escape(path) + r"(?![A-Za-z0-9_./-])", plan.text)):
            raise MinorMalformed("coordinator-path-outside-plan")
    return paths


def _coordinator_conflict(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, paths: list[str], base: str) -> bool:
    for other in ordered_members(record):
        if other["version"] == member["version"] or _merged_on_base(ck, rctx, record, other, base):
            continue
        claims = other.get("implementation")
        if claims:
            _ctx, status, _retired = _worker_context(ck, rctx, record, other, rctx.budget, canonical_merged=False)
            reads = effective_read_paths(ck, rctx, record, other)
            if status != "met" or any(_overlap(p, q) for p in paths for q in [*reads, *claims["write_paths"], *other.get("coordinator_paths", [])]):
                return True
        else:
            branch = rctx._git_out("rev-parse", "--verify", "-q", f"refs/heads/{other['source_branch']}^{{commit}}")
            if other.get("start_head") or (branch and _ancestor(rctx, branch, base) != "met"):
                return True
    return False


def _implementation_refusal(ck: ModuleType, version: str, reason: str) -> int:
    print(f"BLOCKED: member-implementation ({version})")
    print(f"reason: {reason}")
    return ck.EXIT_BLOCKED


@minor_writer
def cmd_record_member_implement_start(ck: ModuleType, args: argparse.Namespace) -> int:
    """Reserve explicit scopes for one approved linked worktree, independently of release order."""
    rctx = repo_context(ck, args)
    token, version = args.minor, args.member
    parse_minor(ck, token)
    state = load_minor(ck, rctx, token, args.session, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.forced:
        print(state.forced[0])
        return state.forced[1]
    record = state.record
    if record is None:
        raise ck.Malformed("no minor run record for this scope and session")
    member = next((m for m in ordered_members(record) if m["version"] == version), None)
    if member is None:
        raise ck.Malformed(f"{version} is not a member of {token}")
    if not _controller_valid(rctx, record):
        return _implementation_refusal(ck, version, "controller-identity-mismatch")
    try:
        raw = Path(args.worktree)
        root = raw.resolve()
        if not raw.is_absolute() or raw != root:
            raise MinorMalformed("invalid-implementation-worktree")
        with Path(args.claims).open(encoding="utf-8") as handle:
            claims = _claims(rctx, token, root, json.load(handle), ck=ck, record=record, member=member, for_admission=True)
    except (OSError, ValueError, MinorMalformed) as exc:
        return _implementation_refusal(ck, version, str(exc) if isinstance(exc, MinorMalformed) else "invalid-implementation-claims")
    head = rctx._git_out("rev-parse", "--verify", "-q", f"{args.head}^{{commit}}")
    if not head or args.head != head:
        return _implementation_refusal(ck, version, "invalid-implementation-base")
    proposal = {"base_head": head, "worktree": str(root), "branch": member["source_branch"],
                **claims, "started": ck._now()}
    existing = member.get("implementation")
    if existing:
        frozen = {k: v for k, v in existing.items() if k != "started"}
        # A resume may repeat the original claims after a captured permit-member-paths append.
        original = {**frozen, "write_paths": [p for p in frozen.get("write_paths", []) if p not in _member_paths_added(member)]}
        if {k: v for k, v in proposal.items() if k != "started"} not in (frozen, original):
            return _implementation_refusal(ck, version, "implementation-already-started")
        proposal = existing
        claims = {k: existing[k] for k in ("depends_on", "read_paths", "write_paths")}
    problem = _dependencies(ck, rctx, record, version, claims, head)
    if problem:
        return _implementation_refusal(ck, version, problem)
    candidate = {**member, "implementation": proposal}
    worker, status, _retired = _worker_context(ck, rctx, record, candidate, rctx.budget, canonical_merged=False, admission=not bool(existing))
    if worker is None or status != "met":
        return _implementation_refusal(ck, version, "implementation-worktree-unverified")
    if not existing and (worker._git_out("rev-parse", "HEAD") != head or worker._git_out("status", "--porcelain")):
        return _implementation_refusal(ck, version, "implementation-base-not-clean-head")
    integration = _integration_ref(rctx, _target(record))
    if not integration or _ancestor(rctx, head, integration) != "met":
        return _implementation_refusal(ck, version, "implementation-base-not-integrated")
    reads = effective_read_paths(ck, rctx, record, member, candidate) if existing else claims["read_paths"]
    for other in ordered_members(record):
        if other["version"] == version or _merged_on_base(ck, rctx, record, other, head):
            continue
        implementation = other.get("implementation")
        if not implementation:
            branch = rctx._git_out("rev-parse", "--verify", "-q", f"refs/heads/{other['source_branch']}^{{commit}}")
            if other.get("start_head") or (branch and _ancestor(rctx, branch, integration) != "met"):
                return _implementation_refusal(ck, version, "legacy-member-without-claims")
            continue
        _other_ctx, other_status, _ = _worker_context(ck, rctx, record, other, rctx.budget, canonical_merged=False)
        if other_status != "met":
            return _implementation_refusal(ck, version, "active-implementation-unverified")
        other_reads = effective_read_paths(ck, rctx, record, other)
        if any(_overlap(w, p) for w in claims["write_paths"] for p in [*other_reads, *implementation["write_paths"], *other.get("coordinator_paths", [])]) or any(
            _overlap(w, p) for w in [*implementation["write_paths"], *other.get("coordinator_paths", [])] for p in reads
        ):
            return _implementation_refusal(ck, version, "implementation-scope-conflict")
    if not existing:
        record.setdefault("implementation_controller", {"repo_root": str(rctx.root), "git_common_dir": _common_dir(rctx, rctx.root)})
        member["implementation"] = proposal
        record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
        active = ck._MINOR_LEASE.get()
        active["minor_execution_activation"] = {"member": version, "role": "implementation", "record_sha256": active["expected"]}
        try:
            ck._write_record(record_file(ck, rctx, token), record)
        finally:
            active.pop("minor_execution_activation", None)
    print(f"IMPLEMENTING {version} base_head={head}")
    return 0


def cmd_check_member(ck: ModuleType, args: argparse.Namespace) -> int:
    """Read-only parent-bound member projection; never creates or rebinds approval."""
    rctx = minor_context(ck, args.repo)
    parse_minor(ck, args.minor)
    state = load_minor(ck, rctx, args.minor, args.session, accept_completed=True, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.forced:
        print(state.forced[0])
        return state.forced[1]
    record = state.record
    if record is None:
        raise ck.Malformed("no minor run record for this scope and session")
    members = ordered_members(record)
    index = next((i for i, m in enumerate(members) if m["version"] == args.member), None)
    if index is None:
        raise ck.Malformed(f"{args.member} is not a member of {args.minor}")
    member = members[index]
    plans = scan_plans(rctx.root, *parse_minor(ck, args.minor))
    plan = next(p for p in plans if p.version == args.member)
    notices = []
    result = evaluate_member(ck, rctx, record, member, plan, notices)
    gate = member_gate(ck, rctx, str(record["repo"]), members[index - 1] if index else None, member)
    lines = [("member.gate", gate), *result.lines]
    missing = [pid for pid, status in lines if status not in _MET]
    line = "INCOMPLETE: " + " ".join(missing) if missing else f"PLAN COMPLETE {plan.rel} {rctx._git_out('rev-parse', 'HEAD')} {record['nonce']}"
    code = ck.EXIT_INCOMPLETE if missing else ck.EXIT_COMPLETE
    if gate == GATE_VIOLATED:
        line, code = f"BLOCKED: member-gate ({args.member})", ck.EXIT_BLOCKED
    for notice in [*state.notices, *notices]:
        print(f"notice: {notice}", file=sys.stderr)
    print(line)
    if args.json:
        print(json.dumps({"verdict": line, "exit": code, "minor": args.minor, "member": args.member,
                          "predicates": dict(lines), "implementation": member.get("implementation"),
                          "base_head": (ck.project(record, args.member) or {}).get("start_head")}, sort_keys=True))
    else:
        for predicate, status in lines:
            print(f"{predicate} {status}")
    return code


@minor_writer
def cmd_record_block(ck: ModuleType, args: argparse.Namespace) -> int:
    """Append an open blocker to the minor record, naming the member when one is given."""
    rctx = repo_context(ck, args)
    token = args.minor
    parse_minor(ck, token)
    if args.category not in ck.BLOCKER_CATEGORIES:
        raise ck.Malformed(f"unknown blocker category: {args.category}")
    session = None if args.session in (None, "auto") else args.session
    # A completed record still takes a blocker: its completion is signed, so this cannot be forged.
    state = load_minor(ck, rctx, token, session, accept_completed=True, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    record = state.record
    if record is None:
        if state.forced is not None:
            print(state.forced[0])
            return state.forced[1]
        print("no minor run record for this scope and session", file=sys.stderr)
        return ck.EXIT_MALFORMED
    member = None
    if args.member:
        member = next((m for m in effective_members(ck, record) if m.get("version") == args.member), None)
        if member is None:
            raise ck.Malformed(f"{args.member} is not a member of {token}")
    approved = ({str(c.get("class")) for c in member_classes(record, member) if isinstance(c, dict)}
                if member else _classes(record))
    request = ck._json_request(getattr(args, 'request', '{}'))
    uncovered = args.approval_class == 'gap-migration' and ck.uncovered_gap_request(record, request)
    items = getattr(args, "items", None) or []
    if items:
        if args.category != "approval-not-covered" or args.approval_class != "gap-migration":
            raise ck.Malformed("--item requires approval-not-covered and gap-migration")
        if len(items) > 100 or any(not re.fullmatch(r"v\d+\.\d+#[A-Z]{2,4}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", item) for item in items):
            raise ck.Malformed("invalid scoped approval item")
        ledgers, unreadable = load_ledgers(rctx.root)
        if unreadable or any(ledger.problems for ledger in ledgers):
            raise ck.Malformed("approval items cannot be verified from ledgers")
        known = {f"v{ledger.minor[0]}.{ledger.minor[1]}#{item.gid}": item for ledger in ledgers for item in ledger.items}
        if any(item not in known for item in items):
            raise ck.Malformed("unknown scoped approval item")
        bound, named = migration_class(record)
        if all(item in bound and (not known[item].sensitive() or item in named) for item in items):
            raise ck.Malformed("the approvals already cover every requested item")
    if not items and args.approval_class and args.approval_class in approved and not uncovered:
        print(f"rejected: the approvals already answer {args.approval_class}", file=sys.stderr)
        return ck.EXIT_MALFORMED
    entry = {"category": args.category, "evidence": args.evidence[:2000], "open": True, "at": ck._now(),
             'approval_class': args.approval_class, 'request': request,
             'purpose': getattr(args, 'purpose', None), 'why': getattr(args, 'why', None)}
    if items:
        if "items" in entry["request"] and entry["request"]["items"] != sorted(set(items)):
            raise ck.Malformed("conflicting scoped approval items")
        entry["request"]["items"] = sorted(set(items))
    if member is not None:
        entry["version"] = args.member
    approval_binding.add_blocker(record, entry)
    ck._write_record(record_file(ck, rctx, token), record)
    suffix = f" ({args.member})" if member is not None else ""
    print(f"BLOCKED: {args.category}{suffix}")
    return ck.EXIT_BLOCKED


# --------------------------------------------------------------------------- single-plan carry and archive
#
# A one-plan run ends by recording every gap it leaves open in the next version and,
# when it is the last unshipped plan of its minor, by archiving the minor. The rules
# are owned by the completion contract, "Single-plan carry and archive"; the writes
# are `minor_close.py carry --plan` and `minor_close.py archive --plan`.

# Gap ids repeat across a ledger's version sections (`#### WN-3 (v4.13.7): ...` and
# `#### WN-3 (v4.13.8): ...`), so a one-plan carry names its source by version and id.
CARRIED_FROM_RE = re.compile(
    r"^\s*-\s*\*\*Carried from\*\*:\s*(?P<version>v\d+\.\d+\.\d+)(?:#(?P<id>" + GAP_ID + r"))?(?![A-Za-z0-9-])",
    re.MULTILINE,
)
PLAN_MIGRATED_FROM_RE = re.compile(
    r"\*\*Migrated from\*\*:\s*(?P<version>v\d+\.\d+\.\d+)#(?P<id>" + GAP_ID + r")(?![A-Za-z0-9-])"
)
_SECTION_VERSION_RE = re.compile(r"^(v\d+\.\d+\.\d+)\b")
PLAN_CARRY_REASON = "user-deferred"


def section_version(section: str) -> str | None:
    """The `vX.Y.Z` a ledger `## ` section heading names, or None."""
    found = _SECTION_VERSION_RE.match(section.strip())
    return found.group(1) if found else None


def carry_target(version: str, last: bool) -> str:
    """Where a plan's open gaps go: the next patch's section, or the next minor's `.0`."""
    major, minor, patch = version_order(version)[:3]
    return f"v{major}.{minor + 1}.0" if last else f"v{major}.{minor}.{patch + 1}"


def last_plan_status(ck: ModuleType, rctx: RepoContext, version: str, repo: str) -> str:
    """`met` when every other non-superseded plan of the version's minor is shipped.

    Then this plan is the minor's last, so its run carries every open gap of the
    minor to the next minor and archives the minor. `cannot-verify` when a plan's
    release cannot be read.
    """
    major, minor = minor_of(version)
    try:
        plans = scan_plans(rctx.root, major, minor, strict=False)
    except MinorMalformed:
        return "cannot-verify"
    for plan in plans:
        if plan.version == version or plan.status == "superseded":
            continue
        state = shipped(ck, rctx, repo, plan.version)
        if state != "met":
            return "unmet" if state == "unmet" else "cannot-verify"
    return "met"


def _ledger_items_at(rctx: RepoContext, commit: str, minor: tuple[int, int]) -> list[GapItem] | None:
    """Every item of the minor's ledger as committed at `commit`; [] when none existed."""
    for rel in ledger_rels(*minor):
        status, out = _ledger_blob(rctx, commit, rel)
        if status == "cannot-verify":
            return None
        if status == "met":
            return parse_ledger(out)
    return []


def archive_normalized_plan(text: str, rel: str, archive_tree: str, origin_tree: str) -> str:
    """`text` read at `rel` with every relative link replaced by its repository target and
    the archive tree mapped back to its active tree, so the move's link repairs vanish."""
    import posixpath
    from minor_close import rewrite_links, rewrite_mentions

    def mapper(path: str) -> str:
        if path == archive_tree or path.startswith(archive_tree + "/"):
            return origin_tree + path[len(archive_tree):]
        return path

    text, _links = rewrite_links(text, posixpath.dirname(rel), "", mapper)
    text, _mentions = rewrite_mentions(text, archive_tree, origin_tree, markdown=True)
    return text


def plan_migration_met(
    ledgers: list[Ledger], ledger: Ledger, item: GapItem, *,
    proof_cache: dict[str, tuple[str, ...]] | None = None,
) -> bool:
    """A last plan's `- MIGRATED to vX.(Y+1).0` item: a copy in the next minor names its
    version and id (`**Migrated from**: vX.Y.Z#ID`), so a repeated id never matches.
    A minor close writes the minor form (`vX.Y#ID`); it is accepted only when one
    migrated item in the source ledger carries the id, so it still names exactly one item.
    Pass the run's `proof_cache` when checking many items: it holds the parsed visible
    lines of each ledger body, which is the same for every item (BG-12)."""
    if item.state != "migrated" or str(item.target) != next_minor(ledger.token()) + ".0":
        return False
    label = f"{section_version(item.section)}#{item.gid}"
    reason, _copy = migration_copy_status(
        ledgers, str(item.target), ledger, item, label=label, allow_carried=True, proof_cache=proof_cache,
    )
    migrated_with_id = sum(other.gid == item.gid and other.state == "migrated" for other in ledger.items)
    if reason == "migration-target-missing" and migrated_with_id == 1:
        reason, _copy = migration_copy_status(
            ledgers, str(item.target), ledger, item, allow_carried=True, proof_cache=proof_cache,
        )
    return reason == "migration-copy-complete"



def carried_copy(ledger: Ledger, version: str, gid: str) -> bool:
    """True when a later version's section holds an item carried from `version#gid`."""
    for item in ledger.items:
        later = section_version(item.section)
        if later is None or version_order(later) <= version_order(version):
            continue
        if any(m.group("version") == version and (m.group("id") or item.gid) == gid
               for m in CARRIED_FROM_RE.finditer(item.body)):
            return True
    return False


def gaps_carried_status(
    ck: ModuleType, rctx: RepoContext, version: str, record: dict | None, last: str,
) -> str:
    """`gaps.carried` for a one-plan run (completion contract, "Single-plan carry and archive")."""
    if last == "cannot-verify":
        return "cannot-verify"
    minor = minor_of(version)
    ledgers, unreadable = load_ledgers(rctx.root)
    own = [l for l in ledgers if l.minor == minor]
    if unreadable and any(minor_of_rel(r) == minor for r in unreadable):
        return "cannot-verify"
    if not own:
        return "met"
    if len(own) > 1 or own[0].problems:
        return "cannot-verify"
    ledger = own[0]
    for item in ledger.items:
        mine = section_version(item.section) == version
        if last == "met":
            if item.state == "open" or (item.state == "migrated" and not plan_migration_met(
                    ledgers, ledger, item, proof_cache=rctx.migration_proof_lines)):
                return "unmet"
        elif mine and item.state != "resolved":
            return "unmet"
    start = str((record or {}).get("start_head") or "")
    if not start:
        return "met"
    baseline = _ledger_items_at(rctx, start, minor)
    if baseline is None:
        return "cannot-verify"
    for old in baseline:
        if section_version(old.section) != version or old.state != "open":
            continue
        # An item is its section's version plus its id: ids repeat across sections.
        if any(section_version(i.section) == version and i.gid == old.gid for i in ledger.items):
            continue  # still in its section: judged above
        if not carried_copy(ledger, version, old.gid):
            return "unmet"  # deleted, or moved without saying where it came from
    return "met"


def minor_of_rel(rel: str) -> tuple[int, int] | None:
    found = re.search(r"v(\d+)\.(\d+)/known-gaps\.md$", rel)
    return (int(found.group(1)), int(found.group(2))) if found else None


def empty_dirs_status(rctx: RepoContext) -> str:
    """`archive.empty-dirs`: no directory under docs/releases/ is left empty."""
    base = rctx.root / "docs" / "releases"
    if not base.is_dir():
        return "met"
    for path in sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        try:
            if path.is_dir() and not any(path.iterdir()):
                return "unmet"
        except OSError:
            return "cannot-verify"
    return "met"


# One typed execution-permission history for the four reviewed added members.
_EXECUTION_ACTION = "permit-member-execution-paths"
_EXECUTION_REGISTRY = "catalog/hooks/settings.json"
_EXECUTION_PAGE_FIELDS = {"action", "scope", "record_nonce", "repo", "owner_session", "record_sha256",
    "controller", "member", "plan_path", "plan_sha256", "source_branch", "target_branch",
    "amendment_sha256", "worker_identity", "implementation_sha256", "start_head", "integration_head",
    "push_remote_url", "sequence", "previous_history_sha256", "capability_kind", "role", "write_paths", "hook_recipe", "git_common_dir"}


def _execution_rule(plan_path: object, plan_sha256: object) -> dict:
    """The declared execution eligibility of one plan identity; an undeclared plan is ineligible."""
    rule = (declared_rules(plan_path, plan_sha256) or {}).get("execution")
    if rule is None:
        raise MinorMalformed("minor-execution-member-ineligible")
    return rule


def execution_capability(plan_path: object, plan_sha256: object) -> tuple[str, str, tuple[str, ...]]:
    """Closed eligibility is distinct from captured permission and active admission."""
    rule = _execution_rule(plan_path, plan_sha256)
    return rule["kind"], rule["role"], tuple(rule["paths"])


def _execution_json(text: str) -> object:
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise MinorMalformed("minor-execution-duplicate-json-key")
            value[key] = item
        return value
    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=lambda value: (_ for _ in ()).throw(MinorMalformed("minor-execution-invalid-json-constant")))
    except (ValueError, TypeError, UnicodeError) as exc:
        raise MinorMalformed("minor-execution-invalid-json") from exc


def _execution_recipe(plan_path: object, plan_sha256: object, text: str) -> dict | None:
    if execution_capability(plan_path, plan_sha256)[0] != "hook-registration":
        return None
    heading = "### Native Execution Registration Recipe"
    if text.splitlines().count(heading) != 1:
        raise MinorMalformed("minor-execution-recipe-missing-or-ambiguous")
    section = text.split(heading, 1)[1]
    match = re.match(r"\s*```json\s*\n(.*?)\n```(?:\n|$)", section, re.DOTALL)
    if not match:
        raise MinorMalformed("minor-execution-recipe-not-json")
    recipe = _execution_json(match[1])
    _execution_recipe_valid(plan_path, plan_sha256, recipe)
    return recipe


def _execution_recipe_valid(plan_path: object, plan_sha256: object, recipe: object) -> None:
    """The declared eligibility validates, but never synthesizes, a frozen recipe."""
    rule = _execution_rule(plan_path, plan_sha256)
    if rule["kind"] != "hook-registration":
        if recipe is not None:
            raise MinorMalformed("minor-execution-ci-has-hook-recipe")
        return
    if not isinstance(recipe, dict) or recipe != rule.get("recipe"):
        raise MinorMalformed("minor-execution-recipe-outside-eligibility")


def validate_execution_page(page: object) -> dict:
    """Validate the complete display contract without granting authority."""
    if not isinstance(page, dict) or set(page) != _EXECUTION_PAGE_FIELDS:
        raise MinorMalformed("minor-execution-page-fields-invalid")
    kind, role, eligible = execution_capability(page.get("plan_path"), page.get("plan_sha256"))
    if (page["action"] != _EXECUTION_ACTION or page["scope"] != {"kind": "minor", "minor": "v4.15"}
            or str(page["repo"]).lower() != "bendourthe/nexus-hub"
            or page["capability_kind"] != kind or page["role"] != role
            or not isinstance(page["write_paths"], list) or not page["write_paths"]
            or any(not isinstance(p, str) or p not in eligible for p in page["write_paths"])
            or page["write_paths"] != sorted(set(page["write_paths"]))
            or not str(page["plan_path"]).rsplit("/", 1)[-1].startswith(str(page["member"]) + "-")
            or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
            or type(page["sequence"]) is not int or page["sequence"] < 1
            or page["start_head"] is not None):
        raise MinorMalformed("minor-execution-page-scope-invalid")
    for name in ("record_sha256", "plan_sha256", "amendment_sha256", "previous_history_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(page[name])):
            raise MinorMalformed("minor-execution-page-hash-invalid")
    for name in ("record_nonce", "owner_session", "plan_path", "source_branch", "target_branch", "push_remote_url"):
        if not isinstance(page[name], str) or not page[name] or any(ord(c) < 32 for c in page[name]):
            raise MinorMalformed("minor-execution-page-identity-invalid")
    worker = page["worker_identity"]
    if (not isinstance(worker, dict) or set(worker) != {"worktree", "branch", "base_head"}
            or worker["branch"] != page["source_branch"]
            or not isinstance(worker["worktree"], str) or not Path(worker["worktree"]).is_absolute()
            or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(worker["base_head"]))
            or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(page["integration_head"]))
            or (role == "implementation" and page["implementation_sha256"] is not None)
            or (role == "coordinator" and not re.fullmatch(r"[0-9a-f]{64}", str(page["implementation_sha256"])) )):
        raise MinorMalformed("minor-execution-page-worker-invalid")
    _execution_recipe_valid(page["plan_path"], page["plan_sha256"], page["hook_recipe"])
    return page


def _execution_member(ck: ModuleType, record: dict, version: str) -> tuple[dict, dict, dict]:
    originals = record.get("members", [])
    declared = [declared_for_member(m) for m in originals]
    if (record.get("minor") != "v4.15" or str(record.get("repo")).lower() != "bendourthe/nexus-hub"
            or not originals or any(rules is None or not rules.get("original") for rules in declared)
            or sorted(rules["plan_path"] for rules in declared) != sorted(declared_frozen_plan_paths())):
        raise ck.MinorConflict("minor-execution-original-scope-ineligible")
    members = effective_members(ck, record)
    for amendment in record.get("minor_amendments", []):
        for descriptor in amendment["page"]["members"]:
            if descriptor["version"] == version:
                execution_capability(descriptor["plan_path"], descriptor["plan_sha256"])
                member = next(m for m in members if m["version"] == version)
                return member, descriptor, amendment
    raise ck.MinorConflict("minor-execution-member-not-added")


def _execution_capture_valid(ck, record, page, accepted, *, capture=False):
    # The first ordinary implementation initializes common-dir metadata on an
    # origin controller without changing generation. It is not a handoff. Keep
    # the immutable captured page and its code unchanged, and normalize only
    # this independently bound metadata addition for the existing validator.
    current = record.get("implementation_controller")
    before = page.get("controller")
    view = record
    if (before == {"repo_root": record.get("repo_root")} and isinstance(current, dict)
            and set(current) == {"repo_root", "git_common_dir"}
            and current["repo_root"] == record.get("repo_root")
            and current["git_common_dir"] == page.get("git_common_dir")):
        view = {**record, "implementation_controller": before}
    return _v415_capture_valid(ck, view, page, accepted, _EXECUTION_ACTION, verify_capture=capture)


def _granted_after_start(implementation: dict, accepted: object) -> bool:
    """True for a started-member grant: captured strictly after the member's implementation started.

    A dormant grant captured before admission must still be covered by the admitted write paths;
    a grant captured after start is itself the authority that adds its plan-listed paths.
    """
    try:
        started = dt.datetime.fromisoformat(str(implementation.get("started")))
        at = dt.datetime.fromisoformat(str(accepted.get("at")))  # type: ignore[union-attr]
    except (TypeError, ValueError, AttributeError):
        return False
    return started.tzinfo is not None and at.tzinfo is not None and at > started


def execution_permission_history(ck: ModuleType, record: dict, *, capture: bool = False) -> list[dict]:
    if not _require_execution_protocol(ck, record, MINOR_EXECUTION_PROTOCOL):
        return []
    key = ck._secret(create=False)
    if key is None or not hmac.compare_digest(str(record.get("approvals_hmac", "")), _sign(ck, record, key)):
        raise ck.MinorConflict("minor-execution-unverified")
    prefix, seen = [], set()
    entries = record["minor_execution_permissions"]
    # A member may appear more than once only when a dormant implementation permission was
    # re-captured for a moved or rebased worker; the latest entry is the effective one.
    latest = {e["page"].get("member"): i for i, e in enumerate(entries, 1)
              if isinstance(e, dict) and isinstance(e.get("page"), dict)}
    for sequence, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            raise ck.MinorConflict("minor-execution-history-invalid")
        try:
            page = validate_execution_page(entry["page"])
            member, frozen, amendment = _execution_member(ck, record, page["member"])
            if page["member"] in seen:
                before = [e["page"] for e in prefix if e["page"]["member"] == page["member"]][-1]
                if not _execution_supersedes(before, page):
                    raise ck.MinorConflict("minor-execution-history-invalid")
            if (page["record_nonce"] != record["nonce"]
                    or page["repo"] != record["repo"] or page["sequence"] != sequence
                    or (record.get("implementation_controller", {}).get("git_common_dir") is not None
                        and page["git_common_dir"] != record["implementation_controller"]["git_common_dir"])
                    or page["previous_history_sha256"] != _amendment_digest(prefix)
                    or page["amendment_sha256"] != _amendment_digest(amendment)
                    or any(page[name] != frozen[name] for name in ("plan_path", "plan_sha256", "source_branch", "target_branch"))
                    or not _execution_capture_valid(ck, record, page, entry["accepted"], capture=capture)):
                raise ck.MinorConflict("minor-execution-history-invalid")
            implementation = member.get("implementation")
            if implementation is not None and latest.get(page["member"]) == sequence:
                identity = {name: implementation.get(name) for name in ("worktree", "branch", "base_head")}
                if identity != page["worker_identity"]:
                    raise ck.MinorConflict("minor-execution-worker-identity-changed")
                if (page["role"] == "implementation"
                        and not set(page["write_paths"]) <= set(implementation.get("write_paths", []))
                        and not _granted_after_start(implementation, entry["accepted"])):
                    raise ck.MinorConflict("minor-execution-worker-paths-changed")
                if page["role"] == "coordinator" and _manifest_implementation_sha256(member) != page["implementation_sha256"]:
                    raise ck.MinorConflict("minor-execution-original-claims-changed")
        except (KeyError, TypeError, ValueError, MinorMalformed) as exc:
            raise ck.MinorConflict("minor-execution-history-invalid") from exc
        seen.add(page["member"])
        prefix.append(entry)
    return prefix


def _execution_supersedes(before: dict, after: dict) -> bool:
    """A re-capture may change only the worker identity of a dormant implementation permission."""
    fixed = ("member", "role", "capability_kind", "write_paths", "hook_recipe", "implementation_sha256",
             "plan_path", "plan_sha256", "source_branch", "target_branch", "amendment_sha256")
    return (before["role"] == "implementation" and all(before[name] == after[name] for name in fixed)
            and before["worker_identity"] != after["worker_identity"])


def _execution_worker_unmoved(rctx: RepoContext, member: dict, identity: dict) -> bool:
    """True when the member branch's only worktree is still the captured path at the captured head.

    A cheap local read so an identical repeat reports success without the full page rebuild;
    any doubt returns False and falls through to the complete checks.
    """
    rc, listing = rctx.run([rctx.git, "-C", str(rctx.root), "worktree", "list", "--porcelain", "-z"])
    if rc:
        return False
    found = []
    for block in listing.split("\0\0"):
        fields = block.split("\0")
        if f"branch refs/heads/{member['source_branch']}" in fields and fields[0].startswith("worktree "):
            head = next((f[5:] for f in fields if f.startswith("HEAD ")), None)
            found.append((str(Path(fields[0][9:]).resolve()), head))
    return found == [(identity["worktree"], identity["base_head"])]


def effective_execution_history(ck: ModuleType, record: dict) -> list[dict]:
    """The latest entry per member, in history order; superseded dormant entries are omitted."""
    history = execution_permission_history(ck, record)
    last = {entry["page"]["member"]: entry for entry in history}
    return [entry for entry in history if last[entry["page"]["member"]] is entry]


def execution_permission_paths(ck: ModuleType, record: dict, member: dict, role: str, *, for_admission: bool = False) -> list[str]:
    """One effective owner; a captured dormant permission is not ordinary write authority."""
    for entry in effective_execution_history(ck, record):
        page = entry["page"]
        if page["member"] != member.get("version") or page["role"] != role:
            continue
        current, _descriptor, _amendment = _execution_member(ck, record, page["member"])
        active = bool(current.get("implementation")) if role == "implementation" else bool(current.get("start_head"))
        if active or for_admission:
            return list(page["write_paths"])
    return []


def execution_registration_delta(ck: ModuleType, record: dict, member: dict, before_text: str, after_text: str) -> bool:
    """Only the complete captured registration append may differ structurally."""
    entry = next((e for e in effective_execution_history(ck, record)
                  if e["page"]["member"] == member.get("version") and e["page"]["capability_kind"] == "hook-registration"), None)
    if entry is None:
        return False
    try:
        before, after = _execution_json(before_text), _execution_json(after_text)
        if not isinstance(before, dict) or not isinstance(after, dict):
            return False
        if approval_binding.canonical({k: v for k, v in before.items() if k != "hooks"}) != approval_binding.canonical({k: v for k, v in after.items() if k != "hooks"}):
            return False
        left, right = before.get("hooks", {}), after.get("hooks", {})
        if not isinstance(left, dict) or not isinstance(right, dict):
            return False
        if approval_binding.canonical(before) == approval_binding.canonical(after):
            return True
        recipe = entry["page"]["hook_recipe"]["hooks"]
        expected = json.loads(json.dumps(left))
        for event, groups in recipe.items():
            old = expected.setdefault(event, [])
            if not isinstance(old, list) or any(not isinstance(group, dict) for group in old):
                return False
            for group in groups:
                if group not in old:
                    old.append(group)
        return approval_binding.canonical(left) != approval_binding.canonical(expected) and approval_binding.canonical(right) == approval_binding.canonical(expected)
    except (MinorMalformed, KeyError, TypeError, ValueError):
        return False


def check_minor_execution_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    had, has = (any(name in value for name in _EXECUTION_FIELDS) for value in (previous, record))
    if not had and not has:
        return
    if had and not has:
        raise ck.MinorConflict("minor-execution-history-removed")
    old = execution_permission_history(ck, previous) if had else []
    new = execution_permission_history(ck, record)
    if len(new) < len(old) or approval_binding.canonical(new[:len(old)]) != approval_binding.canonical(old):
        raise ck.MinorConflict("minor-execution-not-append-only")
    active = ck._MINOR_LEASE.get()
    if len(new) != len(old):
        entry = new[-1]
        grant = {"entry_sha256": _amendment_digest(entry), "record_sha256": entry["page"]["record_sha256"]}
        if (len(new) != len(old) + 1 or not active or active.get("minor_execution_append") != grant
                or active["expected"] != grant["record_sha256"]
                or not _execution_capture_valid(ck, record, entry["page"], entry["accepted"], capture=True)):
            raise ck.MinorConflict("minor-execution-append-not-captured")
        strip = lambda value: {k: v for k, v in value.items() if k not in {*_EXECUTION_FIELDS, "approvals_hmac"}}
        if approval_binding.canonical(strip(previous)) != approval_binding.canonical(strip(record)):
            raise ck.MinorConflict("minor-execution-unrelated-append-change")
    for entry in old:
        page = entry["page"]
        left, _, _ = _execution_member(ck, previous, page["member"])
        right, _, _ = _execution_member(ck, record, page["member"])
        field = "implementation" if page["role"] == "implementation" else "start_head"
        if not left.get(field) and right.get(field):
            grant = {"member": page["member"], "role": page["role"], "record_sha256": active["expected"] if active else None}
            if not active or active.get("minor_execution_activation") != grant:
                raise ck.MinorConflict("minor-execution-activation-not-native")
            paths = right["implementation"]["write_paths"] if page["role"] == "implementation" else right.get("coordinator_paths", [])
            if not set(page["write_paths"]) <= set(paths):
                raise ck.MinorConflict("minor-execution-activation-paths-missing")


def _execution_unclaimed_sensitive(rctx: RepoContext, integration: str) -> bool:
    if not v415_index_flags_visible(rctx):
        return True
    for args in (("diff", "--name-only", "--no-renames", "-z", integration, "HEAD", "--"),
                 ("diff", "--name-only", "--no-renames", "-z", "HEAD", "--"),
                 ("diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD", "--"),
                 ("ls-files", "--others", "--exclude-standard", "-z")):
        rc, output = rctx.run([rctx.git, "-C", str(rctx.root), *args])
        if rc or any(_sensitive_write(rctx, p, []) for p in output.split("\0") if p):
            return True
    return False


def _execution_worker_base(ck: ModuleType, rctx: RepoContext, worker: RepoContext, start_head: str, integration: str) -> str:
    """Observe the worker commit and its integration ancestry without changing it."""
    rc, output = worker.run([worker.git, "-C", str(worker.root), "rev-parse", "HEAD"])
    head = output.strip()
    if rc != 0 or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ck.Malformed("minor-execution-worker-head-unverifiable")
    for older, newer in ((head, integration), (start_head, head)):
        observed = _ancestor(rctx, older, newer)
        if observed == "cannot-verify":
            raise ck.Malformed("minor-execution-worker-base-unverifiable")
        if observed != "met":
            raise ck.Malformed("minor-execution-worker-base-not-integrated")
    return head


def _execution_worker_identity(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, integration: str, role: str) -> dict:
    rc, listing = rctx.run([rctx.git, "-C", str(rctx.root), "worktree", "list", "--porcelain", "-z"])
    roots = []
    for block in listing.split("\0\0"):
        fields = block.split("\0")
        if f"branch refs/heads/{member['source_branch']}" in fields and fields[0].startswith("worktree "):
            roots.append(Path(fields[0][9:]))
    if rc or len(roots) != 1:
        raise ck.Malformed("minor-execution-worker-not-unique")
    raw, root = roots[0], roots[0].resolve()
    if (not raw.is_absolute() or raw != root or root == rctx.root
            or any(p.is_symlink() for p in [raw, *raw.parents])
            or _common_dir(rctx, root) != _common_dir(rctx, rctx.root)):
        raise ck.Malformed("minor-execution-worker-invalid")
    worker = ck.RepoContext(root, rctx.budget)
    if not v415_index_flags_visible(worker):
        raise ck.Malformed("minor-execution-worker-index-unverifiable")
    worker_plans = scan_plans(root, 4, 15)
    worker_plan = next((p for p in worker_plans if p.version == member["version"]), None)
    if (worker_plan is None or not member_identity_ok(ck, member, worker_plan)
            or worker._git_out("symbolic-ref", "--quiet", "--short", "HEAD") != member["source_branch"]):
        raise ck.Malformed("minor-execution-worker-plan-or-branch-unverified")
    if role == "implementation":
        started = member.get("implementation")
        if started is not None:
            # Started-member route: the admitted worker only, clean, at its recorded place.
            if (not isinstance(started, dict) or not isinstance(started.get("worktree"), str)
                    or Path(started["worktree"]).resolve() != root
                    or started.get("branch") != member["source_branch"]):
                raise ck.Malformed("minor-execution-started-worker-moved")
            if worker._git_out("status", "--porcelain"):
                raise ck.Malformed("minor-execution-started-worker-dirty")
            return {name: started[name] for name in ("worktree", "branch", "base_head")}
        if worker._git_out("status", "--porcelain"):
            raise ck.Malformed("minor-execution-worker-already-started-or-dirty")
        head = _execution_worker_base(ck, rctx, worker, str(record["start_head"]), integration)
        return {"worktree": str(root), "branch": member["source_branch"], "base_head": head}
    implementation = member.get("implementation")
    if not isinstance(implementation, dict):
        raise ck.Malformed("minor-execution-coordinator-worker-missing")
    _ctx, status, _ = _worker_context(ck, rctx, record, member, rctx.budget, canonical_merged=False)
    if status != "met" or _execution_unclaimed_sensitive(worker, integration):
        raise ck.Malformed("minor-execution-original-scope-unverified")
    return {name: implementation[name] for name in ("worktree", "branch", "base_head")}


def _plan_declared_write_paths(text: str) -> set[str]:
    """`write_paths` of the worker claims object in the plan's ownership section; empty when absent."""
    heading = "## Implementation dependencies and ownership"
    start = text.find(heading)
    if start < 0:
        return set()
    end = text.find("\n## ", start + len(heading))
    for line in text[start:end if end >= 0 else len(text)].splitlines():
        candidate = line.strip().strip("`").strip()
        if not candidate.startswith("{") or '"depends_on"' not in candidate:
            continue
        try:
            value = _execution_json(candidate)
        except MinorMalformed:
            continue
        paths = value.get("write_paths") if isinstance(value, dict) else None
        if isinstance(paths, list) and all(isinstance(p, str) for p in paths):
            return set(paths)
    return set()


def execution_permission_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict, version: str, value: object,
                              *, check_remote: bool = True) -> dict:
    try:
        return _execution_permission_page(ck, rctx, token, record, version, value, check_remote=check_remote)
    except MinorMalformed as exc:
        raise ck.Malformed(str(exc)) from exc


def _execution_permission_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict, version: str, value: object,
                               *, check_remote: bool = True) -> dict:
    member, frozen, amendment = _execution_member(ck, record, version)
    kind, role, eligible = execution_capability(frozen["plan_path"], frozen["plan_sha256"])
    if token != "v4.15" or not isinstance(record, ck.MinorSnapshot) or member.get("start_head"):
        raise ck.Malformed("minor-execution-not-current-unstarted-snapshot")
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    if not isinstance(value, dict) or set(value) != {"write_paths"} or not isinstance(value["write_paths"], list) or not value["write_paths"]:
        raise ck.Malformed("minor-execution-invalid-request")
    try:
        paths = sorted(_literal_path(rctx.root, p) for p in value["write_paths"])
        if len(set(paths)) != len(paths) or any(p not in eligible for p in paths):
            raise MinorMalformed("minor-execution-path-outside-eligibility")
        plan = next(p for p in scan_plans(rctx.root, 4, 15) if p.version == version)
        if not member_identity_ok(ck, member, plan) or any(not re.search(r"(?<![A-Za-z0-9_./-])" + re.escape(p) + r"(?![A-Za-z0-9_./-])", plan.text) for p in paths):
            raise MinorMalformed("minor-execution-path-outside-frozen-plan")
        if role == "implementation" and member.get("implementation") is not None:
            declared = _plan_declared_write_paths(plan.text)
            if any(p not in declared for p in paths):
                raise MinorMalformed("minor-execution-path-outside-plan-write-paths")
        recipe = _execution_recipe(frozen["plan_path"], frozen["plan_sha256"], plan.text)
    except (StopIteration, MinorMalformed) as exc:
        raise ck.Malformed(str(exc) or "minor-execution-plan-missing") from exc
    history = execution_permission_history(ck, record)
    prior = [e["page"] for e in history if e["page"]["member"] == version]
    integration = _integration_ref(rctx, member["target_branch"])
    head = rctx._git_out("rev-parse", integration) if integration else None
    rc, committed = rctx.run([rctx.git, "-C", str(rctx.root), "show", f"{head}:{plan.rel}"]) if head else (1, "")
    if rc or ck.plan_hash_text(committed) != frozen["plan_sha256"] or _execution_unclaimed_sensitive(rctx, head):
        raise ck.Malformed("minor-execution-integrated-plan-or-original-scope-unverified")
    # Remote observations (push route, publication state) contribute no page field. They run in full
    # before the approval round is consumed; the post-consume rebuild skips them so a transient
    # network failure cannot spend the user's approval.
    if check_remote:
        route = ck.repo_host.verify_push_route(rctx.root, rctx.push_remote_url, git=rctx.git, run=rctx.run, branch=member["target_branch"])[0]
        if route != "met":
            raise ck.Malformed("minor-execution-push-route-unverified")
        publication, _merge = _merge_commit(ck, rctx, record["repo"], member["source_branch"])
        if publication != "not-merged":
            raise ck.Malformed("minor-execution-publication-unverified-or-merged")
    worker = _execution_worker_identity(ck, rctx, record, member, head, role)
    if _coordinator_conflict(ck, rctx, record, member, paths, head):
        raise ck.Malformed("minor-execution-active-conflict")
    controller = record.get("implementation_controller") or {"repo_root": record["repo_root"]}
    page = {"action": _EXECUTION_ACTION, "scope": {"kind": "minor", "minor": token},
        "record_nonce": record["nonce"], "repo": record["repo"], "owner_session": record["session_id"],
        "record_sha256": record.loaded_sha256, "controller": controller, "member": version,
        "git_common_dir": _common_dir(rctx, rctx.root),
        **{name: frozen[name] for name in ("plan_path", "plan_sha256", "source_branch", "target_branch")},
        "amendment_sha256": _amendment_digest(amendment), "worker_identity": worker,
        "implementation_sha256": _manifest_implementation_sha256(member) if role == "coordinator" else None,
        "start_head": None, "integration_head": head, "push_remote_url": rctx.push_remote_url,
        "sequence": len(history) + 1, "previous_history_sha256": _amendment_digest(history),
        "capability_kind": kind, "role": role, "write_paths": paths, "hook_recipe": recipe}
    page = validate_execution_page(page)
    # A second capture is only a dormant implementation re-capture for a moved or rebased worker:
    # same paths, recipe and role, a different worker identity, and (checked above by the worker
    # identity read) an implementation that has not started.
    if prior and not _execution_supersedes(prior[-1], page):
        raise ck.Malformed("minor-execution-member-already-permitted")
    return page


@minor_writer
def cmd_record_permit_member_execution_paths(ck: ModuleType, args: argparse.Namespace) -> int:
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, rctx, args.minor, args, record, "permit-member-execution-paths")
    if routed is not None:
        return routed
    try:
        value = _execution_json(Path(args.execution).read_text(encoding="utf-8"))
    except (OSError, MinorMalformed) as exc:
        raise ck.Malformed("minor-execution-request-unreadable") from exc
    execution_permission_history(ck, record, capture=True)
    if _completed_execution_retry(ck, rctx, record, args, value):
        print(f"PERMITTED {args.member} original execution-path capture already persisted; current execution authorization is unchanged")
        return 0
    prior = [e["page"] for e in effective_execution_history(ck, record) if e["page"]["member"] == args.member]
    if prior:
        if not (isinstance(value, dict) and set(value) == {"write_paths"}
                and isinstance(value["write_paths"], list) and value["write_paths"]
                and all(isinstance(path, str) for path in value["write_paths"])
                and sorted(value["write_paths"]) == prior[0]["write_paths"]):
            raise ck.Malformed("minor-execution-member-already-permitted")
        current, _descriptor, _amendment = _execution_member(ck, record, args.member)
        if (prior[0]["role"] != "implementation" or current.get("implementation") is not None
                or _execution_worker_unmoved(rctx, current, prior[0]["worker_identity"])):
            _finish_owner_recovery(ck, rctx, args.minor, record['session_id'], _EXECUTION_ACTION, member=args.member)
            print(f"PERMITTED {args.member} execution paths already captured")
            return 0
        try:
            # Same request for a dormant implementation permission: a changed worker identity is a
            # re-capture; an unchanged one is the identical already-captured action.
            page = execution_permission_page(ck, rctx, args.minor, record, args.member, value)
        except ck.Malformed as exc:
            if str(exc) != "minor-execution-member-already-permitted":
                raise
            _finish_owner_recovery(ck, rctx, args.minor, record['session_id'], _EXECUTION_ACTION, member=args.member)
            print(f"PERMITTED {args.member} execution paths already captured")
            return 0
    else:
        page = execution_permission_page(ck, rctx, args.minor, record, args.member, value)
    # Verify before spending. The approval code is single-use, and this recheck used to run only
    # after it was spent, so a recheck that ran out of budget burned the approval and wrote
    # nothing. Each expensive stage gets its own budget, as the controller handoff does.
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    if execution_permission_page(ck, rctx, args.minor, record, args.member, value, check_remote=False) != page:
        return ck._refused("page-changed")
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    consumed = _consume(ck, rctx, args.minor, _EXECUTION_ACTION, page, args.session, record["session_id"], text=args.text)
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    if execution_permission_page(ck, rctx, args.minor, record, args.member, value, check_remote=False) != page:
        return ck._refused("page-changed")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": _amendment_digest(page),
        "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
        "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
        "authorization_context": pending.get("capture")}}
    record["minor_execution_format"] = MINOR_EXECUTION_PROTOCOL
    record.setdefault("minor_execution_permissions", []).append(entry)
    active = ck._MINOR_LEASE.get()
    active["minor_execution_append"] = {"entry_sha256": _amendment_digest(entry), "record_sha256": page["record_sha256"]}
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    try:
        ck._write_record(record.record_path, record)
    finally:
        active.pop("minor_execution_append", None)
    _finish_owner_recovery(ck, rctx, args.minor, record['session_id'], _EXECUTION_ACTION, member=args.member)
    print(f"PERMITTED {args.member} exact execution paths; ordinary admission still required")
    return 0


# One captured decision subtracts one exact literal read file from one unpublished member's effective reservations.
_READ_CORRECTION_ACTION = "correct-read"
_READ_CORRECTION_FIELD = "member_read_corrections"
_READ_CORRECTION_PAGE_FIELDS = {"action", "scope", "record_nonce", "repo", "controller", "owner_session", "record_sha256",
    "member", "plan_sha256", "implementation_sha256", "source_branch", "target_branch",
    "original_read_paths", "original_write_paths", "path"}


def _read_correction_entries(member: dict) -> list:
    entries = member.get(_READ_CORRECTION_FIELD, [])
    return entries if isinstance(entries, list) else []


def _read_correction_paths(ck: ModuleType, record: dict, member: dict) -> set[str]:
    """Exact reads released by authenticated entries; an invalid entry releases nothing."""
    return {entry["page"]["path"] for entry in _read_correction_entries(member)
            if _read_correction_entry_valid(ck, record, member, entry)}


def _read_correction_path(ck: ModuleType, implementation: dict, path: object) -> str:
    """Only an exact literal recorded read qualifies: never a write, a directory or a file under a directory read."""
    if (not isinstance(path, str) or not path or path != path.strip() or path.endswith("/") or "\\" in path
            or any(c in path for c in ":*?[]") or any(not p or p in (".", "..") for p in path.split("/"))):
        raise ck.Malformed("read-correction-not-literal")
    lowered = path.casefold()
    if any(lowered == w.casefold().rstrip("/") for w in implementation["write_paths"]):
        raise ck.Malformed("read-correction-write-path")
    reads = implementation["read_paths"]
    if any(r.endswith("/") and lowered.startswith(r.casefold()) for r in reads):
        raise ck.Malformed("read-correction-directory-read")
    if path not in reads:
        raise ck.Malformed("read-correction-not-a-read")
    return path


def read_correction_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                         version: str | None, path: object) -> dict | None:
    """The exact captured page, or None when this member's file is already corrected."""
    member = next((m for m in ordered_members(record) if m.get("version") == version), None)
    if member is None:
        raise ck.Malformed("read-correction-unknown-member")
    implementation = member.get("implementation")
    if (not isinstance(implementation, dict) or not isinstance(implementation.get("read_paths"), list)
            or not isinstance(implementation.get("write_paths"), list)):
        raise ck.Malformed("read-correction-member-not-admitted")
    if member.get(V415_CI_READ_CORRECTION):
        raise ck.Malformed("read-correction-bound-permissions")
    if isinstance(path, str) and path in _read_correction_paths(ck, record, member):
        return None
    if member.get("archived"):
        raise ck.Malformed("read-correction-member-finished")
    if member.get("start_head"):
        raise ck.Malformed("read-correction-member-started")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    literal = _read_correction_path(ck, implementation, path)
    return {"action": _READ_CORRECTION_ACTION, "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": member["version"], "plan_sha256": member["plan_sha256"],
            "implementation_sha256": _manifest_implementation_sha256(member),
            "source_branch": member["source_branch"], "target_branch": member["target_branch"],
            "original_read_paths": list(implementation["read_paths"]),
            "original_write_paths": list(implementation["write_paths"]), "path": literal}


def _read_correction_entry_valid(ck: ModuleType, record: dict, member: dict, entry: object, *, verify_capture: bool = False) -> bool:
    """Authenticate one stored decision: its page fields, genuine capture and the unchanged claims."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        mode_variant = isinstance(accepted, dict) and accepted.get("origin") == "mode-authorized"
        fields = approval_binding.MODE_ENTRY_FIELDS if mode_variant else {
            "at", "page_sha256", "round_nonce", "code", "rendered_at", "text", "allow_short_reply",
            "authorization_context"}
        implementation = member.get("implementation")
        if (not isinstance(page, dict) or set(page) != _READ_CORRECTION_PAGE_FIELDS
                or not isinstance(accepted, dict) or set(accepted) != fields or not isinstance(implementation, dict)):
            return False
        if (page["action"] != _READ_CORRECTION_ACTION or page["scope"] != {"kind": "minor", "minor": record["minor"]}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or page["member"] != member["version"] or page["plan_sha256"] != member["plan_sha256"]
                or page["source_branch"] != member["source_branch"] or page["target_branch"] != member["target_branch"]
                or page["original_read_paths"] != implementation["read_paths"]
                or not isinstance(page["original_write_paths"], list)
                or not isinstance(page["path"], str) or page["path"] not in implementation["read_paths"]
                or any(page["path"].casefold() == w.casefold().rstrip("/") for w in implementation["write_paths"])
                or page["implementation_sha256"] != _manifest_implementation_sha256(member)
                or not isinstance(page["owner_session"], str) or not page["owner_session"]
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
                or not isinstance(accepted["at"], str) or not accepted["at"]
                or (not mode_variant and (type(accepted["allow_short_reply"]) is not bool
                                          or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))))):
            return False
        key = ck._secret(create=False)
        if mode_variant:
            return approval_binding.mode_accepted_valid(key, record, _READ_CORRECTION_ACTION, page, accepted)
        if (key is None or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])
                or accepted["page_sha256"] != hashlib.sha256(approval_binding.canonical(page)).hexdigest()):
            return False
        context = accepted["authorization_context"]
        if (not isinstance(accepted["text"], str) or not accepted["text"]
                or not isinstance(context, dict)
                or not approval_binding.capture_context_valid(context)
                or context["session_id"] != page["owner_session"]
                or context["prompt_sha256"] != approval_binding.digest(accepted["text"])
                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        allowed = {approval_page.plain_line(_READ_CORRECTION_ACTION, str(record["minor"]), accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        return accepted["text"] in allowed and (not verify_capture or approval_binding.consumed_capture_valid(
            ck._runs_dir(), context, accepted["rendered_at"]))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, approval_page.PageError):
        return False


def _read_correction_restore(ck: ModuleType, rctx: RepoContext, record: dict, member: dict, head: str) -> bool:
    """The ordered publication start restores the raw reads unless another unmerged member now claims a released file."""
    entries = _read_correction_entries(member)
    if not entries or any(not _read_correction_entry_valid(ck, record, member, entry) for entry in entries):
        return False
    released = [entry["page"]["path"] for entry in entries]
    for other in ordered_members(record):
        if other["version"] == member["version"] or _merged_on_base(ck, rctx, record, other, head):
            continue
        claims = other.get("implementation")
        if claims and any(_overlap(w, p) for w in [*claims["write_paths"], *other.get("coordinator_paths", [])] for p in released):
            return False
    return True


def check_read_correction_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every native writer keeps accepted entries; only a consumed leased decision appends one, only the start restores."""
    old = {m.get("version"): m for m in _member_list(previous)}
    new = {m.get("version"): m for m in _member_list(record)}
    active = ck._MINOR_LEASE.get()
    appending = active is not None and "read_correction_append" in active
    if not appending and not any(_READ_CORRECTION_FIELD in m for m in [*old.values(), *new.values()]):
        return
    added = []
    for version in old.keys() | new.keys():
        left, right = old.get(version, {}).get(_READ_CORRECTION_FIELD, []), new.get(version, {}).get(_READ_CORRECTION_FIELD, [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) < len(left)
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left)):
            raise ck.MinorConflict("read-correction-not-append-only")
        if left:
            if (version not in new or approval_binding.canonical(old[version].get("implementation"))
                    != approval_binding.canonical(new[version].get("implementation"))
                    or any(old[version].get(k) != new[version].get(k) for k in ("source_branch", "target_branch"))):
                raise ck.MinorConflict("read-correction-claims-changed")
            if old[version].get("start_head") != new[version].get("start_head"):
                restore = {"member": version, "head": new[version].get("start_head"),
                           "record_sha256": active["expected"] if active else None}
                if (old[version].get("start_head") or not restore["head"] or not active
                        or approval_binding.canonical(active.get("read_correction_restore")) != approval_binding.canonical(restore)
                        or not _read_correction_restore(ck, rctx, previous, old[version], restore["head"])):
                    raise ck.MinorConflict("read-correction-restore-not-native")
                restored = json.loads(json.dumps(record))
                target = next(m for m in _member_list(restored) if m.get("version") == version)
                for key in ("start_head", "started", "coordinator_paths"):
                    if key in old[version]:
                        target[key] = old[version][key]
                    else:
                        target.pop(key, None)
                original = json.loads(json.dumps(previous))
                restored.pop("approvals_hmac", None)
                original.pop("approvals_hmac", None)
                if approval_binding.canonical(restored) != approval_binding.canonical(original):
                    raise ck.MinorConflict("read-correction-unrelated-restore-change")
        added.extend((version, entry) for entry in right[len(left):])
    if not added:
        if appending:
            raise ck.MinorConflict("read-correction-captured-append-missing")
        return
    if len(added) != 1 or not active:
        raise ck.MinorConflict("read-correction-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
             "record_sha256": active["expected"]}
    if version not in old or approval_binding.canonical(active.get("read_correction_append")) != approval_binding.canonical(grant):
        raise ck.MinorConflict("read-correction-append-not-captured")
    restored = json.loads(json.dumps(record))
    target = next(m for m in _member_list(restored) if m.get("version") == version)
    target[_READ_CORRECTION_FIELD].pop()
    if _READ_CORRECTION_FIELD not in old[version]:
        target.pop(_READ_CORRECTION_FIELD)
    restored.pop("approvals_hmac", None)
    original = json.loads(json.dumps(previous))
    original.pop("approvals_hmac", None)
    if approval_binding.canonical(restored) != approval_binding.canonical(original):
        raise ck.MinorConflict("read-correction-unrelated-record-change")
    page = entry.get("page", {})
    if (old[version].get("start_head") or page.get("record_sha256") != active["expected"]
            or page.get("owner_session") != previous.get("session_id")
            or approval_binding.canonical(page.get("controller")) != approval_binding.canonical(
                previous.get("implementation_controller") or {"repo_root": previous.get("repo_root")})
            or page.get("path") in {e.get("page", {}).get("path") for e in _read_correction_entries(old[version])}
            or not _read_correction_entry_valid(ck, record, new[version], entry, verify_capture=True)):
        raise ck.MinorConflict("read-correction-invalid-entry")


@minor_writer
def cmd_record_correct_read(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine one-file decision; the member's raw claims are never rewritten."""
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    page = read_correction_page(ck, rctx, args.minor, record, args.member, args.path)
    if page is None:
        print(f"ALREADY corrected the read reservation of {args.member}")
        return 0
    def apply(rec: dict, decision: dict, mode: object, at: str) -> tuple[str, tuple[str, dict]]:
        accepted = approval_binding.mode_accepted(
            ck._secret(create=False) or b'', _READ_CORRECTION_ACTION, page, decision, mode, at)
        entry = {'page': page, 'accepted': accepted}
        next(m for m in ordered_members(rec) if m['version'] == args.member).setdefault(
            _READ_CORRECTION_FIELD, []).append(entry)
        grant = {'member': args.member, 'entry_sha256': hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
                 'record_sha256': page['record_sha256']}
        return (f'CORRECTED {args.member} read reservation for one exact file; ordinary reservation resumes at its publication start', ('read_correction_append', grant))

    routed = _mode_route_minor(ck, rctx, args.minor, args, record, 'correct-read', apply)
    if routed is not None:
        return routed
    consumed = _consume(ck, rctx, args.minor, _READ_CORRECTION_ACTION, page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    member = next(m for m in ordered_members(record) if m["version"] == args.member)
    member.setdefault(_READ_CORRECTION_FIELD, []).append(entry)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["read_correction_append"] = {"member": args.member,
        "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("read_correction_append", None)
    print(f"CORRECTED {args.member} read reservation for one exact file; ordinary reservation resumes at its publication start")
    return 0


# One captured decision appends exact literal files to one admitted member's worker write list.
_MEMBER_PATHS_ACTION = "permit-member-paths"
_MEMBER_PATHS_FIELD = "member_path_permissions"
_MEMBER_PATHS_PAGE_FIELDS = {"action", "scope", "record_nonce", "repo", "controller", "owner_session", "record_sha256",
    "member", "plan_sha256", "implementation_sha256", "source_branch", "target_branch", "original_write_paths", "write_paths"}
_MEMBER_PATHS_BOUND_FIELDS = ("manifest_coordinator_permissions", V415_OUTPUT_PERMISSION, V415_CI_READ_CORRECTION,
                              "historical_scope_supplements", _READ_CORRECTION_FIELD)


def _member_list(record: dict) -> list[dict]:
    """Original and amended members as stored, for write guards that see only raw records."""
    return [m for key in ("members", "minor_amendment_members") for m in record.get(key, []) if isinstance(m, dict)]


def _member_paths_input(ck: ModuleType, filename: str | None) -> object:
    try:
        return json.loads(Path(filename).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        raise ck.Malformed("member-paths-unreadable-input") from None


def _member_paths_literals(ck: ModuleType, rctx: RepoContext, token: str, value: object) -> list[str]:
    """Literal, unreserved, non-sensitive files only; each failure has its own named reason."""
    if not isinstance(value, dict) or set(value) != {"write_paths"} or not isinstance(value["write_paths"], list) or not value["write_paths"]:
        raise ck.Malformed("member-paths-invalid-input")
    paths = []
    for path in value["write_paths"]:
        try:
            if not isinstance(path, str) or path.endswith("/"):
                raise MinorMalformed("directory-or-non-string")
            paths.append(_literal_path(rctx.root, path))
        except MinorMalformed:
            raise ck.Malformed("member-paths-not-literal") from None
    if len({p.casefold() for p in paths}) != len(paths):
        raise ck.Malformed("member-paths-duplicate")
    tracked = rctx._git_out("ls-files", "-z").split("\0")
    if any(_sensitive_write(rctx, p, tracked) for p in paths):
        raise ck.Malformed("member-paths-sensitive")
    protected = _coordinator_paths(rctx, token, tracked)
    if any(_coordinator_name(p) or any(_overlap(p, q) for q in protected) for p in paths):
        raise ck.Malformed("member-paths-coordinator-reserved")
    return paths


def _member_paths_added(member: dict) -> set[str]:
    """Files a valid captured entry appended to the member's frozen write list."""
    entries = member.get(_MEMBER_PATHS_FIELD, [])
    if not isinstance(entries, list):
        return set()
    return {p for entry in entries if isinstance(entry, dict) and isinstance(entry.get("page"), dict)
            and isinstance(entry["page"].get("write_paths"), list) for p in entry["page"]["write_paths"]}


def member_paths_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict,
                      version: str | None, value: object) -> dict | None:
    """The exact captured page, or None when every requested file is already in the write list."""
    member = next((m for m in ordered_members(record) if m.get("version") == version), None)
    if member is None:
        raise ck.Malformed("member-paths-unknown-member")
    implementation = member.get("implementation")
    if not isinstance(implementation, dict) or not isinstance(implementation.get("write_paths"), list):
        raise ck.Malformed("member-paths-member-not-admitted")
    if member.get("archived"):
        raise ck.Malformed("member-paths-member-finished")
    if any(member.get(name) for name in _MEMBER_PATHS_BOUND_FIELDS):
        raise ck.Malformed("member-paths-bound-permissions")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    state, _merge = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
    if state == "merged":
        raise ck.Malformed("member-paths-member-finished")
    if state != "not-merged":
        raise ck.Malformed("member-paths-publication-unverified")
    paths = _member_paths_literals(ck, rctx, token, value)
    present = {p.casefold() for p in implementation["write_paths"]}
    added = sorted(p for p in paths if p.casefold() not in present)
    if not added:
        return None
    base = rctx._git_out("rev-parse", "HEAD")
    after = False
    for other in ordered_members(record):
        if other["version"] == version:
            after = True
            continue
        claims = other.get("implementation")
        if not isinstance(claims, dict) or (base and _merged_on_base(ck, rctx, record, other, base)):
            continue
        # A member published later only reads the path today and refreshes onto the integration base before its own gate.
        held = [*claims.get("write_paths", []), *other.get("coordinator_paths", [])]
        if not after:
            held += claims.get("read_paths", [])
        if any(_overlap(p, q) for p in added for q in held):
            raise ck.Malformed("member-paths-active-conflict")
    return {"action": _MEMBER_PATHS_ACTION, "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": member["version"], "plan_sha256": member["plan_sha256"],
            "implementation_sha256": _manifest_implementation_sha256(member),
            "source_branch": member["source_branch"], "target_branch": member["target_branch"],
            "original_write_paths": list(implementation["write_paths"]), "write_paths": added}


def _member_paths_entry_valid(ck: ModuleType, record: dict, member: dict, entry: object, *, verify_capture: bool = False) -> bool:
    """Authenticate one stored decision: its page fields, genuine capture and signed record."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"page", "accepted"}:
            return False
        page, accepted = entry["page"], entry["accepted"]
        fields = {"at", "page_sha256", "round_nonce", "code", "rendered_at", "text", "allow_short_reply", "authorization_context"}
        if (not isinstance(page, dict) or set(page) != _MEMBER_PATHS_PAGE_FIELDS
                or not isinstance(accepted, dict) or set(accepted) != fields):
            return False
        if (page["action"] != _MEMBER_PATHS_ACTION or page["scope"] != {"kind": "minor", "minor": record["minor"]}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or page["member"] != member["version"] or page["plan_sha256"] != member["plan_sha256"]
                or page["source_branch"] != member["source_branch"] or page["target_branch"] != member["target_branch"]
                or not isinstance(page["write_paths"], list) or not page["write_paths"]
                or not isinstance(page["original_write_paths"], list)
                or not isinstance(page["owner_session"], str) or not page["owner_session"]
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["implementation_sha256"]))
                or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
                or not isinstance(accepted["at"], str) or not accepted["at"] or type(accepted["allow_short_reply"]) is not bool
                or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))):
            return False
        key = ck._secret(create=False)
        if (key is None or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])
                or accepted["page_sha256"] != hashlib.sha256(approval_binding.canonical(page)).hexdigest()):
            return False
        context = accepted["authorization_context"]
        if (not isinstance(accepted["text"], str) or not accepted["text"]
                or not isinstance(context, dict)
                or not approval_binding.capture_context_valid(context)
                or context["session_id"] != page["owner_session"]
                or context["prompt_sha256"] != approval_binding.digest(accepted["text"])
                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        allowed = {approval_page.plain_line(_MEMBER_PATHS_ACTION, str(record["minor"]), accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        return accepted["text"] in allowed and (not verify_capture or approval_binding.consumed_capture_valid(
            ck._runs_dir(), context, accepted["rendered_at"]))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, approval_page.PageError):
        return False


def check_member_paths_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every native writer keeps accepted entries; only a consumed leased decision appends one."""
    old = {m.get("version"): m for m in _member_list(previous)}
    new = {m.get("version"): m for m in _member_list(record)}
    if not any(_MEMBER_PATHS_FIELD in m for m in [*old.values(), *new.values()]):
        return
    added = []
    for version in old.keys() | new.keys():
        left, right = old.get(version, {}).get(_MEMBER_PATHS_FIELD, []), new.get(version, {}).get(_MEMBER_PATHS_FIELD, [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) < len(left)
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left)):
            raise ck.MinorConflict("member-paths-not-append-only")
        if left and approval_binding.canonical(old[version].get("implementation")) != approval_binding.canonical(
                new[version].get("implementation")) and len(right) == len(left):
            raise ck.MinorConflict("member-paths-claims-changed")
        added.extend((version, entry) for entry in right[len(left):])
    if not added:
        return
    active = ck._MINOR_LEASE.get()
    if len(added) != 1 or not active:
        raise ck.MinorConflict("member-paths-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
             "record_sha256": active["expected"]}
    if version not in old or approval_binding.canonical(active.get("member_paths_append")) != approval_binding.canonical(grant):
        raise ck.MinorConflict("member-paths-append-not-captured")
    page, before, after = entry.get("page", {}), old[version].get("implementation"), new[version].get("implementation")
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ck.MinorConflict("member-paths-invalid-entry")
    merged = sorted({*before["write_paths"], *page.get("write_paths", [])})
    restored = json.loads(json.dumps(record))
    target = next(m for m in _member_list(restored) if m.get("version") == version)
    target[_MEMBER_PATHS_FIELD].pop()
    if _MEMBER_PATHS_FIELD not in old[version]:
        target.pop(_MEMBER_PATHS_FIELD)
    target["implementation"] = before
    restored.pop("approvals_hmac", None)
    original = json.loads(json.dumps(previous))
    original.pop("approvals_hmac", None)
    if (approval_binding.canonical(restored) != approval_binding.canonical(original)
            or approval_binding.canonical(after) != approval_binding.canonical({**before, "write_paths": merged})):
        raise ck.MinorConflict("member-paths-unrelated-record-change")
    if (page.get("record_sha256") != active["expected"] or page.get("owner_session") != previous.get("session_id")
            or approval_binding.canonical(page.get("controller")) != approval_binding.canonical(
                previous.get("implementation_controller") or {"repo_root": previous.get("repo_root")})
            or page.get("implementation_sha256") != _manifest_implementation_sha256(old[version])
            or page.get("original_write_paths") != before["write_paths"]
            or any(p.casefold() in {q.casefold() for q in before["write_paths"]} for p in page.get("write_paths", []))
            or not _member_paths_entry_valid(ck, record, new[version], entry, verify_capture=True)):
        raise ck.MinorConflict("member-paths-invalid-entry")


@minor_writer
def cmd_record_permit_member_paths(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine exact-files decision; claims other than write_paths never change."""
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    routed = _mode_stop_route(ck, rctx, args.minor, args, record, "permit-member-paths")
    if routed is not None:
        return routed
    page = member_paths_page(ck, rctx, args.minor, record, args.member, _member_paths_input(ck, args.paths))
    if page is None:
        print(f"PERMITTED {args.member} write paths already present")
        return 0
    consumed = _consume(ck, rctx, args.minor, _MEMBER_PATHS_ACTION, page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    entry = {"page": page, "accepted": {"at": ck._now(), "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
             "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
             "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
             "authorization_context": pending.get("capture")}}
    member = next(m for m in ordered_members(record) if m["version"] == args.member)
    # Sorted union: the frozen list is already sorted, so existing entries keep their relative order.
    member["implementation"] = {**member["implementation"],
                                "write_paths": sorted({*member["implementation"]["write_paths"], *page["write_paths"]})}
    member.setdefault(_MEMBER_PATHS_FIELD, []).append(entry)
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["member_paths_append"] = {"member": args.member,
        "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("member_paths_append", None)
    print(f"PERMITTED {args.member} {len(page['write_paths'])} exact write paths")
    return 0


# One captured decision releases the claims of one admitted, unstarted member so other members can be admitted.
# Branches, worktrees and commits are never touched; re-admission is the ordinary member-implement-start.
_WITHDRAW_ACTION = "withdraw-implementation"
_WITHDRAW_FIELD = "implementation_withdrawals"
_WITHDRAW_PAGE_FIELDS = {"action", "scope", "record_nonce", "repo", "controller", "owner_session", "record_sha256",
    "member", "plan_sha256", "implementation", "source_branch", "target_branch", "worker_head"}
_WITHDRAW_IMPLEMENTATION_FIELDS = {"base_head", "worktree", "branch", "depends_on", "read_paths", "write_paths", "started"}
_WITHDRAW_BOUND_FIELDS = (*_MEMBER_PATHS_BOUND_FIELDS, _MEMBER_PATHS_FIELD, "coordinator_paths")


def _withdraw_entries(member: dict) -> list:
    entries = member.get(_WITHDRAW_FIELD, [])
    return entries if isinstance(entries, list) else []


def withdrawal_page(ck: ModuleType, rctx: RepoContext, token: str, record: dict, version: str | None,
                    *, check_remote: bool = True) -> dict:
    """The exact captured page; every refusal has its own named reason and nothing is changed."""
    member = next((m for m in ordered_members(record) if m.get("version") == version), None)
    if member is None:
        raise ck.Malformed("withdraw-unknown-member")
    implementation = member.get("implementation")
    if not isinstance(implementation, dict):
        raise ck.Malformed("withdraw-not-admitted")
    if member.get("archived"):
        raise ck.Malformed("withdraw-member-finished")
    if member.get("start_head"):
        raise ck.Malformed("withdraw-member-started")
    permissions = record.get("minor_execution_permissions")
    if any(member.get(name) for name in _WITHDRAW_BOUND_FIELDS) or (isinstance(permissions, list) and any(
            isinstance(e, dict) and isinstance(e.get("page"), dict) and e["page"].get("member") == version for e in permissions)):
        raise ck.Malformed("withdraw-bound-entries")
    if not isinstance(record, ck.MinorSnapshot):
        raise ck.MinorConflict("minor-snapshot-required")
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict("minor-record-changed")
    if check_remote:
        state, _merge = _merge_commit(ck, rctx, str(record["repo"]), str(member["source_branch"]))
        if state == "merged":
            raise ck.Malformed("withdraw-member-finished")
        if state != "not-merged":
            raise ck.Malformed("withdraw-publication-unverified")
    return {"action": _WITHDRAW_ACTION, "scope": {"kind": "minor", "minor": token},
            "record_nonce": record["nonce"], "repo": record["repo"],
            "controller": record.get("implementation_controller") or {"repo_root": record.get("repo_root")},
            "owner_session": record["session_id"], "record_sha256": record.loaded_sha256,
            "member": member["version"], "plan_sha256": member["plan_sha256"],
            "implementation": json.loads(json.dumps(implementation)),
            "source_branch": member["source_branch"], "target_branch": member["target_branch"],
            "worker_head": rctx._git_out("rev-parse", "--verify", "-q", f"refs/heads/{member['source_branch']}^{{commit}}") or None}


def _withdraw_entry_valid(ck: ModuleType, record: dict, member: dict, entry: object, *, verify_capture: bool = False) -> bool:
    """Authenticate one stored decision: its page fields, the removed claims and the genuine capture."""
    try:
        if not isinstance(entry, dict) or set(entry) != {"implementation", "page", "accepted"}:
            return False
        removed, page, accepted = entry["implementation"], entry["page"], entry["accepted"]
        mode_variant = isinstance(accepted, dict) and accepted.get("origin") == "mode-authorized"
        fields = approval_binding.MODE_ENTRY_FIELDS if mode_variant else {
            "at", "page_sha256", "round_nonce", "code", "rendered_at", "text", "allow_short_reply",
            "authorization_context"}
        if (not isinstance(page, dict) or set(page) != _WITHDRAW_PAGE_FIELDS
                or not isinstance(accepted, dict) or set(accepted) != fields
                or not isinstance(removed, dict) or set(removed) != _WITHDRAW_IMPLEMENTATION_FIELDS):
            return False
        if (page["action"] != _WITHDRAW_ACTION or page["scope"] != {"kind": "minor", "minor": record["minor"]}
                or page["record_nonce"] != record["nonce"] or page["repo"] != record["repo"]
                or page["member"] != member["version"] or page["plan_sha256"] != member["plan_sha256"]
                or page["source_branch"] != member["source_branch"] or page["target_branch"] != member["target_branch"]
                or approval_binding.canonical(page["implementation"]) != approval_binding.canonical(removed)
                or removed["branch"] != member["source_branch"]
                or not (page["worker_head"] is None or isinstance(page["worker_head"], str))
                or not isinstance(page["owner_session"], str) or not page["owner_session"]
                or not re.fullmatch(r"[0-9a-f]{64}", str(page["record_sha256"]))
                or not isinstance(page["controller"], dict) or not page["controller"].get("repo_root")
                or not isinstance(accepted["at"], str) or not accepted["at"]
                or (not mode_variant and (type(accepted["allow_short_reply"]) is not bool
                                          or not re.fullmatch(r"[0-9a-f]{32}", str(accepted["round_nonce"]))))):
            return False
        key = ck._secret(create=False)
        if mode_variant:
            return approval_binding.mode_accepted_valid(key, record, _WITHDRAW_ACTION, page, accepted)
        if (key is None or accepted["code"] != approval_binding.compute_code(key, page, accepted["round_nonce"])
                or accepted["page_sha256"] != hashlib.sha256(approval_binding.canonical(page)).hexdigest()):
            return False
        context = accepted["authorization_context"]
        if (not isinstance(accepted["text"], str) or not accepted["text"]
                or not isinstance(context, dict)
                or not approval_binding.capture_context_valid(context)
                or context["session_id"] != page["owner_session"]
                or context["prompt_sha256"] != approval_binding.digest(accepted["text"])
                or type(context["at"]) not in (int, float) or type(accepted["rendered_at"]) not in (int, float)
                or not float("-inf") < accepted["rendered_at"] <= context["at"] < float("inf")):
            return False
        allowed = {approval_page.plain_line(_WITHDRAW_ACTION, str(record["minor"]), accepted["code"])}
        if accepted["allow_short_reply"]:
            allowed.update(approval_binding.signed_reply_texts())
        return accepted["text"] in allowed and (not verify_capture or approval_binding.consumed_capture_valid(
            ck._runs_dir(), context, accepted["rendered_at"]))
    except (KeyError, TypeError, ValueError, OSError, MinorMalformed, approval_page.PageError):
        return False


def check_implementation_withdrawal_write(ck: ModuleType, rctx: RepoContext, previous: dict, record: dict) -> None:
    """Every native writer keeps the history; only a consumed leased decision removes claims and appends one entry."""
    old = {m.get("version"): m for m in _member_list(previous)}
    new = {m.get("version"): m for m in _member_list(record)}
    active = ck._MINOR_LEASE.get()
    withdrawing = active is not None and "implementation_withdraw" in active
    removed = [v for v, m in old.items() if m.get("implementation") and not (new.get(v) or {}).get("implementation")]
    if not withdrawing and not removed and not any(_WITHDRAW_FIELD in m for m in [*old.values(), *new.values()]):
        return
    added = []
    for version in old.keys() | new.keys():
        left, right = old.get(version, {}).get(_WITHDRAW_FIELD, []), new.get(version, {}).get(_WITHDRAW_FIELD, [])
        if (not isinstance(left, list) or not isinstance(right, list) or len(right) < len(left)
                or approval_binding.canonical(right[:len(left)]) != approval_binding.canonical(left)):
            raise ck.MinorConflict("withdrawal-not-append-only")
        added.extend((version, entry) for entry in right[len(left):])
    if not added:
        if withdrawing:
            raise ck.MinorConflict("withdrawal-captured-append-missing")
        if removed:
            raise ck.MinorConflict("withdrawal-implementation-removed-not-native")
        return
    if len(added) != 1 or not active:
        raise ck.MinorConflict("withdrawal-append-not-captured")
    version, entry = added[0]
    grant = {"member": version, "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
             "record_sha256": active["expected"]}
    if version not in old or approval_binding.canonical(active.get("implementation_withdraw")) != approval_binding.canonical(grant):
        raise ck.MinorConflict("withdrawal-append-not-captured")
    if removed != [version] or version not in new or new[version].get("implementation"):
        raise ck.MinorConflict("withdrawal-implementation-removed-not-native")
    restored = json.loads(json.dumps(record))
    target = next(m for m in _member_list(restored) if m.get("version") == version)
    target[_WITHDRAW_FIELD].pop()
    if _WITHDRAW_FIELD not in old[version]:
        target.pop(_WITHDRAW_FIELD)
    target["implementation"] = old[version]["implementation"]
    restored.pop("approvals_hmac", None)
    original = json.loads(json.dumps(previous))
    original.pop("approvals_hmac", None)
    if approval_binding.canonical(restored) != approval_binding.canonical(original):
        raise ck.MinorConflict("withdrawal-unrelated-record-change")
    page = entry.get("page", {})
    if (old[version].get("start_head") or old[version].get("archived")
            or any(old[version].get(name) for name in _WITHDRAW_BOUND_FIELDS)
            or approval_binding.canonical(entry.get("implementation")) != approval_binding.canonical(old[version]["implementation"])
            or page.get("record_sha256") != active["expected"] or page.get("owner_session") != previous.get("session_id")
            or approval_binding.canonical(page.get("controller")) != approval_binding.canonical(
                previous.get("implementation_controller") or {"repo_root": previous.get("repo_root")})
            or not _withdraw_entry_valid(ck, record, new[version], entry, verify_capture=True)):
        raise ck.MinorConflict("withdrawal-invalid-entry")


@minor_writer
def cmd_record_withdraw_implementation(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision; the member's branch, worktree and commits are never touched."""
    rctx = repo_context(ck, args)
    record = _record_for_add_class(ck, rctx, args.minor, args.session)
    if isinstance(record, int):
        return record
    page = withdrawal_page(ck, rctx, args.minor, record, args.member)
    # Verify before spending: the approval code is single-use, so the page is rebuilt before it is consumed.
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    if withdrawal_page(ck, rctx, args.minor, record, args.member, check_remote=False) != page:
        return ck._refused("page-changed")
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    def apply(rec: dict, decision: dict, mode: object, at: str) -> tuple[str, tuple[str, dict]]:
        accepted = approval_binding.mode_accepted(
            ck._secret(create=False) or b'', _WITHDRAW_ACTION, page, decision, mode, at)
        entry = {'implementation': json.loads(json.dumps(page['implementation'])), 'page': page, 'accepted': accepted}
        target = next(m for m in ordered_members(rec) if m['version'] == args.member)
        target.setdefault(_WITHDRAW_FIELD, []).append(entry)
        del target['implementation']
        grant = {'member': args.member, 'entry_sha256': hashlib.sha256(approval_binding.canonical(entry)).hexdigest(),
                 'record_sha256': page['record_sha256']}
        return (f'WITHDREW {args.member} implementation claims; branch, worktree and commits are unchanged', ('implementation_withdraw', grant))

    routed = _mode_route_minor(ck, rctx, args.minor, args, record, 'withdraw-implementation', apply)
    if routed is not None:
        return routed
    consumed = _consume(ck, rctx, args.minor, _WITHDRAW_ACTION, page, args.session, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    if args.text is not None and approval_binding.normalize(args.text) != approval_binding.normalize(approval_binding.pasted(pending)):
        return ck._refused("approval-not-captured")
    rctx.budget = ck.Budget(MINOR_BUDGET_SECONDS)
    if withdrawal_page(ck, rctx, args.minor, record, args.member, check_remote=False) != page:
        return ck._refused("page-changed")
    entry = {"implementation": json.loads(json.dumps(page["implementation"])), "page": page,
             "accepted": {"at": ck._now(), "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
                          "round_nonce": pending["nonce"], "code": pending["code"], "rendered_at": pending["rendered_at"],
                          "text": approval_binding.pasted(pending), "allow_short_reply": pending.get("allow_short_reply", False),
                          "authorization_context": pending.get("capture")}}
    member = next(m for m in ordered_members(record) if m["version"] == args.member)
    member.setdefault(_WITHDRAW_FIELD, []).append(entry)
    del member["implementation"]
    record["approvals_hmac"] = _sign(ck, record, ck._secret(create=False) or b"")
    active = ck._MINOR_LEASE.get()
    active["implementation_withdraw"] = {"member": args.member,
        "entry_sha256": hashlib.sha256(approval_binding.canonical(entry)).hexdigest(), "record_sha256": page["record_sha256"]}
    try:
        ck._write_record(record_file(ck, rctx, args.minor), record)
    finally:
        active.pop("implementation_withdraw", None)
    print(f"WITHDREW {args.member} implementation claims; branch, worktree and commits are unchanged")
    return 0


def execution_authorization_view(ck: ModuleType, rctx: RepoContext, record: dict, view: dict, version: str, request: dict) -> dict:
    """Derive a capture-only temporary view; never store or inherit its policy."""
    member, frozen, _ = _execution_member(ck, record, version)
    if not v415_index_flags_visible(rctx):
        raise ValueError("execution permission controller index is unverifiable")
    _, role, _ = execution_capability(frozen["plan_path"], frozen["plan_sha256"])
    paths = execution_permission_paths(ck, record, member, role)
    if (set(request) != {"paths"} or not isinstance(request["paths"], list) or not request["paths"]
            or any(not isinstance(p, str) or p not in paths for p in request["paths"])):
        raise ValueError("request is outside active exact execution permission")
    _worker, status, _ = _worker_context(ck, rctx, record, member, rctx.budget, canonical_merged=False)
    if status != "met":
        raise ValueError("execution permission contribution is unverified")
    entry = next(e for e in effective_execution_history(ck, record) if e["page"]["member"] == version)
    temporary = json.loads(json.dumps(view))
    temporary["approvals"].update({"authorization_context": entry["accepted"]["authorization_context"],
        "page_sha256": entry["accepted"]["page_sha256"],
        "classes": [{"class": "ci-security-change", "bound": "Only the captured exact execution capability"}],
        "autonomy_policy": {"planned_actions": [{"class": "ci-security-change", "paths": paths}]}})
    return temporary


def _execution_path_allowed(ck, record, member, path, *, role=None, admission=False):
    if ck is None or record is None or member is None:
        return False
    if role is None:
        rule = (declared_for_member(member) or {}).get("execution")
        role = rule["role"] if rule else "implementation"
    return path in execution_permission_paths(ck, record, member, role, for_admission=admission)


def _permitted_implementation_writes(ck, record, member) -> list[str]:
    """Paths a captured implementation execution permission adds to a started member's write scope."""
    if ck is None or record is None or member is None:
        return []
    return execution_permission_paths(ck, record, member, "implementation")


def _member_write_permitted(ck, record, member, path, *, admission=False):
    """Merge-time check matching the member's write list: implementation paths, plus coordinator
    paths once the member has started, exactly as `writes` adds coordinator_paths after start_head."""
    if _execution_path_allowed(ck, record, member, path, role="implementation", admission=admission):
        return True
    return bool(member.get("start_head")) and _execution_path_allowed(
        ck, record, member, path, role="coordinator", admission=admission)


def _execution_registration_text(ctx, revision):
    path = _EXECUTION_REGISTRY
    if revision == "WORKTREE":
        file = ctx.root / path
        if not file.is_file() or file.is_symlink():
            return None
        return file.read_text(encoding="utf-8")
    if revision == "INDEX":
        rc, listing = ctx.run([ctx.git, "-C", str(ctx.root), "ls-files", "--stage", "--", path])
        reference = ":" + path
    else:
        rc, listing = ctx.run([ctx.git, "-C", str(ctx.root), "ls-tree", "-z", revision, "--", path])
        reference = revision + ":" + path
    # rc -1 is a timed-out git call: no observation ran, so it must read as cannot-verify, never unmet.
    if rc == -1:
        raise ObservationUnavailable("execution.registration")
    if rc:
        return None
    if not listing:
        return "{}" if revision != "INDEX" else None
    if listing.split()[0] not in {"100644", "100755"}:
        return None
    rc, output = ctx.run([ctx.git, "-C", str(ctx.root), "show", reference])
    if rc == -1:
        raise ObservationUnavailable("execution.registration")
    return output if rc == 0 else None


def _execution_registration_audit(ck, ctx, record, member, base, end=None):
    if not _execution_path_allowed(ck, record, member, _EXECUTION_REGISTRY):
        return False
    revisions = [base, end] if end else [base, "HEAD", "INDEX", "WORKTREE"]
    texts = [_execution_registration_text(ctx, revision) for revision in revisions]
    return all(left is not None and right is not None and execution_registration_delta(ck, record, member, left, right)
               for left, right in zip(texts, texts[1:]))
# --------------------------------------------------------------------------- standalone plan repairs
#
# Two reviewed native repair routes for a schema-1 (one-plan) run record, built on the same
# pattern as the derived supplement-scope round: the tool derives everything the page shows,
# a genuine host-captured decision is consumed under the normal rules, and the signed record
# keeps an append-only history that is verified again on every load. The rules are owned by
# the completion contract, "Standalone plan amendment" and "Legacy technical blocker
# resolution".

PLAN_AMENDMENT_PROTOCOL = 1
PLAN_DIFF_DISPLAY_CAP = 196608
PLAN_AMENDMENT_MAX_ENTRIES = 32
PLAN_AMENDMENT_ROW_CAP = 200
PLAN_AMENDMENT_TEXT_CAP = 240
LEGACY_EVIDENCE_MAX_FILES = 10
LEGACY_EVIDENCE_MAX_BYTES = 8 * 1024 * 1024
LEGACY_RESOLVABLE_CATEGORIES = ("platform-unavailable", "unreproducible-red-check")

_HEX64_RE = re.compile(r"^[0-9a-f]{64}\Z")
_HEX40_RE = re.compile(r"^[0-9a-f]{40}\Z")
_PLAN_HEADING_RE = re.compile(r"^#{2,6} ")
_HEADER_FIELD_RE = re.compile(r"^\*\*([^*\n]+)\*\*:[ \t]*(.*)$", re.MULTILINE)
_AUTHORITY_HEADER_KEYS = frozenset(
    {
        "version",
        "branch",
        "target",
        "source",
        "base",
        "tag",
        "release",
        "repository",
        "repo",
        "remote",
        "spend",
        "budget",
        "cap",
    }
)
_AUTHORITY_HEADINGS_RE = re.compile(
    r"\b(?:exclusions?|out of scope|non-goals?|approvals?|authori[sz](?:ation|ed)|spend(?:ing)?|budget|"
    r"cost cap|ask[ -]first|release scope)\b",
    re.IGNORECASE,
)
_AUTHORITY_CLASS_RE = re.compile(
    r"\b(?:push-merge|release-notes|refactor-moves|repush|gap-migration|archive-minor|minor-close-pr|"
    r"cleanup-merged|archive-member|ask-first:[a-z0-9-]+)\b"
)
_ASK_FIRST_RE = re.compile(r"\bask[ -]first\b", re.IGNORECASE)
_SPEND_WORD_RE = re.compile(
    r"\b(?:spend|spending|cap|budget|cost|usd|dollars?|price|pay|paid|billing|credits?)\b",
    re.IGNORECASE,
)
_MONEY_RE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s?(?:USD|dollars?)\b|\bUSD\s?\d[\d,]*(?:\.\d+)?",
    re.IGNORECASE,
)
_LEGACY_SENSITIVE_NAME_RE = re.compile(
    r"(?:\.pem|\.key|\.p12|\.pfx|\.jks|\.keystore|\.kdbx)\Z|^\.netrc\Z|^\.npmrc\Z|^\.pypirc\Z|"
    r"(?:secret|token|password|passwd|credential|private)",
    re.IGNORECASE,
)
_LEGACY_SENSITIVE_CONTENT_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bghp_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}|\bAKIA[0-9A-Z]{16}\b|"
    r"\bsk-[A-Za-z0-9_-]{24,}|\bxox[baprs]-[A-Za-z0-9-]{10,}"
)


class PlanRepairRefusal(Exception):
    """A plan repair that must not proceed, reported as a fixed reason id."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PlanRecordTampered(Exception):
    """The record failed an integrity check that no repair route may excuse."""


def _cap_text(value: object, limit: int = PLAN_AMENDMENT_TEXT_CAP) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _record_state_sha256(record: dict) -> str:
    body = {key: value for key, value in record.items() if key != "approvals_hmac"}
    return hashlib.sha256(approval_binding.canonical(body)).hexdigest()


def _plan_sections(text: str) -> dict[str, tuple[str, list[str]]]:
    """Heading key -> (heading, body lines); a repeated heading is numbered."""
    raw: list[tuple[str, list[str]]] = []
    heading, body = "(header)", []
    for line in text.splitlines():
        if _PLAN_HEADING_RE.match(line):
            raw.append((heading, body))
            heading, body = " ".join(line.lstrip("#").split()), []
        else:
            body.append(line)
    raw.append((heading, body))
    keyed: dict[str, tuple[str, list[str]]] = {}
    seen: dict[str, int] = {}
    for name, lines in raw:
        seen[name] = seen.get(name, 0) + 1
        keyed[name if seen[name] == 1 else f"{name} #{seen[name]}"] = (name, lines)
    return keyed


def _section_changes(old: str, new: str) -> list[dict]:
    import difflib

    before, after = _plan_sections(old), _plan_sections(new)
    rows = []
    for key in [*before, *(key for key in after if key not in before)]:
        left, right = before.get(key), after.get(key)
        if left is None:
            rows.append(
                {
                    "kind": "added",
                    "heading": _cap_text(key),
                    "added": len(right[1]),
                    "removed": 0,
                }
            )
        elif right is None:
            rows.append(
                {
                    "kind": "removed",
                    "heading": _cap_text(key),
                    "added": 0,
                    "removed": len(left[1]),
                }
            )
        elif left[1] != right[1]:
            delta = list(difflib.unified_diff(left[1], right[1], lineterm="", n=0))
            rows.append(
                {
                    "kind": "changed",
                    "heading": _cap_text(key),
                    "added": sum(
                        1
                        for line in delta
                        if line.startswith("+") and not line.startswith("+++")
                    ),
                    "removed": sum(
                        1
                        for line in delta
                        if line.startswith("-") and not line.startswith("---")
                    ),
                }
            )
    return rows


def _plan_tasks(ck: ModuleType, text: str) -> dict[str, tuple[bool, str]]:
    rows: dict[str, tuple[bool, str]] = {}
    for mark, tid, rest in ck.TASK_RE.findall(text):
        rows.setdefault(tid, (mark.lower() == "x", " ".join(rest.split())))
    return rows


def _task_changes(ck: ModuleType, old: str, new: str) -> dict:
    before, after = _plan_tasks(ck, old), _plan_tasks(ck, new)
    return {
        "added": [
            {"id": tid, "checked": after[tid][0], "text": _cap_text(after[tid][1])}
            for tid in after
            if tid not in before
        ],
        "removed": [
            {"id": tid, "checked": before[tid][0], "text": _cap_text(before[tid][1])}
            for tid in before
            if tid not in after
        ],
        "reworded": [
            {
                "id": tid,
                "old": _cap_text(before[tid][1]),
                "new": _cap_text(after[tid][1]),
            }
            for tid in after
            if tid in before and before[tid][1] != after[tid][1]
        ],
        "ticked": sum(
            1 for tid in after if tid in before and not before[tid][0] and after[tid][0]
        ),
        "unticked": sum(
            1 for tid in after if tid in before and before[tid][0] and not after[tid][0]
        ),
    }


def _header_fields(text: str) -> dict[str, str]:
    first = re.search(r"^## ", text, re.MULTILINE)
    head = text[: first.start()] if first else text
    fields = {}
    for key, value in _HEADER_FIELD_RE.findall(head):
        name = key.strip().lower()
        if name in _AUTHORITY_HEADER_KEYS:
            fields[name] = " ".join(value.split())
    return fields


def _money_tokens(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        if _SPEND_WORD_RE.search(line):
            found.extend(
                match.group(0).lower().replace(" ", "")
                for match in _MONEY_RE.finditer(line)
            )
    return found


def _authority_changes(old: str, new: str) -> list[dict]:
    """What differs in approval classes, release scope, spend caps or exclusions; empty when nothing does.

    Mentions never count: only a change in the multiset of authority tokens, in an authority
    header field, or in the body of an authority-named section is reported.
    """
    from collections import Counter

    findings: list[dict] = []
    counters = (
        ("spend", _money_tokens(old), _money_tokens(new)),
        (
            "approval-class",
            _AUTHORITY_CLASS_RE.findall(old),
            _AUTHORITY_CLASS_RE.findall(new),
        ),
        (
            "ask-first",
            [m.group(0).lower() for m in _ASK_FIRST_RE.finditer(old)],
            [m.group(0).lower() for m in _ASK_FIRST_RE.finditer(new)],
        ),
    )
    for label, before, after in counters:
        left, right = Counter(before), Counter(after)
        for token in sorted((right - left).elements()):
            findings.append(
                {"kind": label, "change": "added", "value": _cap_text(token, 80)}
            )
        for token in sorted((left - right).elements()):
            findings.append(
                {"kind": label, "change": "removed", "value": _cap_text(token, 80)}
            )
    fields_before, fields_after = _header_fields(old), _header_fields(new)
    for key in sorted({*fields_before, *fields_after}):
        if fields_before.get(key) != fields_after.get(key):
            findings.append(
                {
                    "kind": "header",
                    "change": "changed",
                    "value": _cap_text(
                        f"{key}: {fields_before.get(key)!r} -> {fields_after.get(key)!r}",
                        200,
                    ),
                }
            )
    before, after = _plan_sections(old), _plan_sections(new)
    for key in sorted({*before, *after}):
        if (
            _AUTHORITY_HEADINGS_RE.search(key)
            and key != "(header)"
            and (before.get(key) or (None, None))[1]
            != (after.get(key) or (None, None))[1]
        ):
            findings.append(
                {"kind": "section", "change": "changed", "value": _cap_text(key, 120)}
            )
    return findings[:50]


def derive_plan_amendment(ck: ModuleType, ctx, record: dict) -> dict:
    """Everything an amendment page shows, computed from git history, the plan file and the record."""
    import difflib

    frozen = record.get("plan_sha256")
    rels = [ctx.rel, *ck.archived_plan_origins(ctx.rel)]
    recorded = record.get("plan")
    if isinstance(recorded, str) and ck.PLAN_REL_RE.match(recorded):
        rels.append(recorded)
    source = ck.approved_plan_source(ctx, rels, frozen)
    derived: dict = {
        "source": source,
        "frozen": frozen,
        "current": ctx.plan_hash(),
        "diff_text": "",
        "sections": [],
        "tasks": {
            "added": [],
            "removed": [],
            "reworded": [],
            "ticked": 0,
            "unticked": 0,
        },
        "authority": [],
        "overflow": False,
    }
    if source is None:
        return derived
    old_normal, new_normal = ck.plan_normalized_text(
        source[2]
    ), ck.plan_normalized_text(ctx.text)
    lines = list(
        difflib.unified_diff(
            old_normal.splitlines(),
            new_normal.splitlines(),
            "approved-plan-in-git",
            "current-working-plan",
            lineterm="",
            n=3,
        )
    )
    derived["diff_text"] = "\n".join(lines) + "\n" if lines else ""
    derived["sections"] = _section_changes(old_normal, new_normal)
    derived["tasks"] = _task_changes(ck, source[2], ctx.text)
    derived["authority"] = _authority_changes(old_normal, new_normal)
    tasks = derived["tasks"]
    derived["overflow"] = len(derived["sections"]) > PLAN_AMENDMENT_ROW_CAP or any(
        len(tasks[name]) > PLAN_AMENDMENT_ROW_CAP
        for name in ("added", "removed", "reworded")
    )
    return derived


def _amendment_page(ctx, record: dict, derived: dict) -> dict:
    if derived["source"] is None:
        raise PlanRepairRefusal("plan-amendment-approved-text-not-found")
    if derived["authority"]:
        raise PlanRepairRefusal("plan-amendment-changes-authority")
    diff_text = derived["diff_text"]
    if derived["overflow"] or len(diff_text.encode("utf-8")) > PLAN_DIFF_DISPLAY_CAP:
        raise PlanRepairRefusal("plan-amendment-too-large")
    commit, path, _text = derived["source"]
    return {
        "action": "amend-plan",
        "scope": {"kind": "plan", "version": ctx.version, "plan": ctx.rel},
        "record_nonce": str(record.get("nonce", "")),
        "record_sha256": _record_state_sha256(record),
        "amendment_index": len(record.get("plan_amendments", [])),
        "old_sha256": derived["frozen"],
        "new_sha256": derived["current"],
        "approved_commit": commit,
        "approved_path": path,
        "diff_sha256": hashlib.sha256(diff_text.encode("utf-8")).hexdigest(),
        "plan_changes": derived["sections"],
        "task_changes": derived["tasks"],
    }


def _plan_repair_record(ck: ModuleType, ctx, session: str) -> dict:
    """The verified, live schema-1 record a repair acts on; anything else raises."""
    if session == "auto":
        raise ck.Malformed("plan repairs need an explicit --session")
    path = ctx.record_path()
    if not path.is_file():
        raise ck.Malformed("no run record for this plan and session")
    record = ck.read_record(ctx, path)
    if record is None:
        raise PlanRecordTampered
    if record.get("schema") != ck.SCHEMA:
        raise PlanRepairRefusal("plan-repair-schema-unsupported")
    if record.get("session_id") != session:
        raise PlanRepairRefusal("session-mismatch")
    key = ck._secret(create=False)
    if key is None or not hmac.compare_digest(
        str(record.get("approvals_hmac", "")),
        ck._sign(
            record,
            key,
            minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL,
            execution_protocol=ck.MINOR_EXECUTION_PROTOCOL,
        ),
    ):
        raise PlanRecordTampered
    if "completed" in record:
        raise PlanRepairRefusal("plan-repair-plan-completed")
    if "plan_amendments" in record and not plan_amendments_valid(ck, ctx, record):
        raise PlanRecordTampered
    if ("rebinds" in record or has_rebind_continuation(record)) and not rebinds_valid(ck, ctx, record):
        raise PlanRecordTampered
    return record


def _amendment_text_found(ck: ModuleType, ctx, entry: dict) -> bool:
    """The approved text of one amendment is still in history: at its recorded commit, else by its hash."""
    old = entry["old_sha256"]
    commit, path = entry["approved_commit"], entry["approved_path"]
    if (
        isinstance(commit, str)
        and _HEX40_RE.match(commit)
        and isinstance(path, str)
        and ck.PLAN_REL_RE.match(path)
    ):
        rc, text = ctx.run([ctx.git, "-C", str(ctx.root), "show", f"{commit}:{path}"])
        if rc == -1:
            raise ObservationUnavailable("plan.amendment")
        if rc == 0 and old in (ck.plan_hash_text(text), ck.legacy_plan_hash_text(text)):
            return True
    rels = [ctx.rel, *ck.archived_plan_origins(ctx.rel)]
    if isinstance(path, str) and ck.PLAN_REL_RE.match(path):
        rels.append(path)
    return ck.approved_plan_source(ctx, rels, old) is not None


_PLAN_AMENDMENT_ENTRY_FIELDS = {
    "old_sha256",
    "new_sha256",
    "diff_sha256",
    "approved_commit",
    "approved_path",
    "at",
    "page",
    "accepted",
}
_PLAN_AMENDMENT_PAGE_FIELDS = {
    "action",
    "scope",
    "record_nonce",
    "record_sha256",
    "amendment_index",
    "old_sha256",
    "new_sha256",
    "approved_commit",
    "approved_path",
    "diff_sha256",
    "plan_changes",
    "task_changes",
}
_PLAN_AMENDMENT_ACCEPTED_FIELDS = {
    "at",
    "page_sha256",
    "round_nonce",
    "code",
    "rendered_at",
    "text",
    "allow_short_reply",
    "authorization_context",
}


def plan_amendments_valid(ck: ModuleType, ctx, record: dict) -> bool:
    """Re-verify the whole amendment chain: shape, hash links, bound pages and the approved text in history."""
    entries = record.get("plan_amendments")
    if (
        not isinstance(entries, list)
        or not entries
        or len(entries) > PLAN_AMENDMENT_MAX_ENTRIES
    ):
        return False
    previous_new = None
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != _PLAN_AMENDMENT_ENTRY_FIELDS:
            return False
        if (
            any(
                not isinstance(entry[name], str) or not _HEX64_RE.match(entry[name])
                for name in ("old_sha256", "new_sha256", "diff_sha256")
            )
            or entry["old_sha256"] == entry["new_sha256"]
        ):
            return False
        if previous_new is not None and entry["old_sha256"] != previous_new:
            return False
        page, accepted = entry["page"], entry["accepted"]
        if (
            not isinstance(page, dict)
            or set(page) != _PLAN_AMENDMENT_PAGE_FIELDS
            or page["action"] != "amend-plan"
            or page["record_nonce"] != record.get("nonce")
            or page["amendment_index"] != index
            or any(
                page[name] != entry[name]
                for name in (
                    "old_sha256",
                    "new_sha256",
                    "diff_sha256",
                    "approved_commit",
                    "approved_path",
                )
            )
            or not isinstance(page["scope"], dict)
            or page["scope"].get("kind") != "plan"
        ):
            return False
        if (
            not isinstance(accepted, dict)
            or set(accepted) != _PLAN_AMENDMENT_ACCEPTED_FIELDS
            or accepted["page_sha256"]
            != hashlib.sha256(approval_binding.canonical(page)).hexdigest()
        ):
            return False
        if not _amendment_text_found(ck, ctx, entry):
            return False
        previous_new = entry["new_sha256"]
    return previous_new == record.get("plan_sha256")


def plan_repair_page(
    ck: ModuleType, ctx, args: argparse.Namespace
) -> tuple[dict, dict | None] | int:
    """The bound page (and display data) for one `record render` of a standalone plan repair."""
    try:
        record = _plan_repair_record(ck, ctx, args.session)
        current = ctx.plan_hash_matches(record["plan_sha256"])
        if args.action == "amend-plan":
            if current:
                raise PlanRepairRefusal("plan-amendment-nothing-to-amend")
            derived = derive_plan_amendment(ck, ctx, record)
            return _amendment_page(ctx, record, derived), {
                "plan_diff": derived["diff_text"]
            }
        if not current:
            raise PlanRecordTampered
        return _legacy_blocker_page(ck, ctx, record, args.blocker, args.evidence), None
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")


def cmd_record_amend_plan(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision; re-bind the record to the amended plan and append the history entry."""
    ctx = ck.Context(args.plan, ck.Budget(ck.BUDGET_SECONDS))
    try:
        record = _plan_repair_record(ck, ctx, args.session)
        if ctx.plan_hash_matches(record["plan_sha256"]):
            raise PlanRepairRefusal("plan-amendment-nothing-to-amend")
        page = _amendment_page(ctx, record, derive_plan_amendment(ck, ctx, record))
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")
    routed = _mode_stop_plan(ck, ctx, args, record, "amend-plan")
    if routed is not None:
        return routed
    consumed = ck._consume(
        ctx, "amend-plan", page, args.session, args.text, record["session_id"]
    )
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    entry = {
        "old_sha256": page["old_sha256"],
        "new_sha256": page["new_sha256"],
        "diff_sha256": page["diff_sha256"],
        "approved_commit": page["approved_commit"],
        "approved_path": page["approved_path"],
        "at": ck._now(),
        "page": page,
        "accepted": {
            "at": ck._now(),
            "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
            "round_nonce": pending["nonce"],
            "code": pending["code"],
            "rendered_at": pending["rendered_at"],
            "text": approval_binding.pasted(pending),
            "allow_short_reply": pending.get("allow_short_reply", False),
            "authorization_context": pending.get("capture"),
        },
    }
    record.setdefault("plan_amendments", []).append(entry)
    record["plan_sha256"] = page["new_sha256"]
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = ck._sign(
        record,
        ck._secret(create=False) or b"",
        minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL,
        execution_protocol=ck.MINOR_EXECUTION_PROTOCOL,
    )
    ck._write_record(ctx.record_path(), record)
    state = ck.load_record(ctx, args.session)
    if state.record is None or state.forced == ck.TAMPERED:
        print("amendment written but the record does not verify", file=sys.stderr)
        return ck._blocked("record-tampered")
    print(
        f"AMENDED plan {ctx.version} {page['old_sha256'][:12]} -> {page['new_sha256'][:12]}"
    )
    return 0


PLAN_ADDABLE_CLASSES = ("carry-gaps", "archive-minor", "minor-close-pr")
PLAN_CLASS_ACTION = "add-plan-class"


def _plan_class_names(ck: ModuleType, args: argparse.Namespace) -> list[str]:
    """The requested closing classes in canonical order; anything else is refused before any round opens."""
    names = getattr(args, "added_class", None)
    names = [names] if isinstance(names, str) else list(names or [])
    if not names:
        raise ck.Malformed("--class is required: " + ", ".join(PLAN_ADDABLE_CLASSES))
    if any(name not in PLAN_ADDABLE_CLASSES for name in names):
        raise ck.Malformed("--class must be one of " + ", ".join(PLAN_ADDABLE_CLASSES))
    if len(set(names)) != len(names):
        raise ck.Malformed("name each --class once")
    return [name for name in PLAN_ADDABLE_CLASSES if name in names]


def _plan_class_record(ck: ModuleType, ctx, session: str) -> dict:
    """The verified, live schema-1 record, still bound to the current plan file."""
    record = _plan_repair_record(ck, ctx, session)
    if not ctx.plan_hash_matches(record["plan_sha256"]):
        raise PlanRepairRefusal("plan-differs-from-record")
    return record


def _record_classes(record: dict) -> list[str]:
    classes = (record.get("approvals") or {}).get("classes") or []
    return [c["class"] for c in classes if isinstance(c, dict) and isinstance(c.get("class"), str)]


def plan_class_page(ck: ModuleType, ctx, record: dict, names: list[str]) -> dict:
    """The canonical page that adds closing classes to a one-plan record."""
    present = _record_classes(record)
    if any(name in present for name in names):
        raise ck.Malformed("the run record already carries a requested class")
    if "minor-close-pr" in names and "archive-minor" not in {*present, *names}:
        raise ck.Malformed("minor-close-pr is valid only with archive-minor")
    return {
        "action": PLAN_CLASS_ACTION,
        "scope": {"kind": "plan", "version": ctx.version, "plan": ctx.rel},
        "record_nonce": str(record.get("nonce", "")),
        "record_sha256": _record_state_sha256(record),
        "classes": names,
        "existing_classes": present,
    }


def plan_class_render_page(ck: ModuleType, ctx, args: argparse.Namespace) -> tuple[dict, None] | int:
    """The bound page for one `record render --action add-class` of a one-plan run."""
    names = _plan_class_names(ck, args)
    try:
        record = _plan_class_record(ck, ctx, args.session)
        return plan_class_page(ck, ctx, record, names), None
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")


def cmd_record_add_plan_class(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision; append exactly the named closing classes to a one-plan record."""
    ctx = ck.Context(args.plan, ck.Budget(ck.BUDGET_SECONDS))
    names = _plan_class_names(ck, args)
    try:
        record = _plan_class_record(ck, ctx, args.session)
        if all(name in _record_classes(record) for name in names):
            print(f"ALREADY ADDED {', '.join(names)} plan {ctx.version}")
            return 0
        page = plan_class_page(ck, ctx, record, names)
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")
    consumed = ck._consume(ctx, PLAN_CLASS_ACTION, page, args.session, args.text, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    stamp = {
        "at": ck._now(),
        "page": page,
        "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
        "round_nonce": pending["nonce"],
        "rendered_at": pending["rendered_at"],
        "authorization_context": pending.get("capture"),
    }
    for name in names:
        record["approvals"]["classes"].append(
            {"class": name, "text": approval_binding.pasted(pending), "added": dict(stamp)})
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = ck._sign(
        record, ck._secret(create=False) or b"",
        minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL, execution_protocol=ck.MINOR_EXECUTION_PROTOCOL)
    ck._write_record(ctx.record_path(), record)
    state = ck.load_record(ctx, args.session)
    if state.record is None or state.forced == ck.TAMPERED:
        print("classes written but the record does not verify", file=sys.stderr)
        return ck._blocked("record-tampered")
    print(f"ADDED {', '.join(names)} plan {ctx.version}")
    return 0


# --------------------------------------------------------------------------- name sensitive gaps
#
# `carry-gaps` is added with no `named` list, so a security or high-severity gap still
# moves only when the owner names it. `record render --action name-gaps` and
# `record name-gaps` are that naming round for a one-plan run: the page lists each id,
# its title and why it reads as sensitive; consuming it adds exactly those ids to the
# existing class's `named` list and appends the round to `named_rounds`. Nothing else
# in the record changes (completion contract, "Naming sensitive gaps").

PLAN_NAME_GAPS_ACTION = "name-gaps"
NAME_GAPS_CAP = 200


def _name_gap_ids(ck: ModuleType, args: argparse.Namespace) -> list[str]:
    """The requested ids as `vX.Y#ID`, sorted; malformed or repeated ids are refused before any round opens."""
    raw = list(getattr(args, "named_gaps", None) or [])
    if not raw:
        raise ck.Malformed("--name-gap is required: a gap id such as v2.17#DF-151")
    if len(raw) > NAME_GAPS_CAP:
        raise ck.Malformed(f"name at most {NAME_GAPS_CAP} gaps in one round")
    ids = []
    for value in raw:
        pid = normalize_gap_id(str(value))
        if pid is None:
            raise ck.Malformed(f"--name-gap {value!r} is not a gap id such as v2.17#DF-151")
        ids.append(pid)
    if len(set(ids)) != len(ids):
        raise ck.Malformed("name each gap once")
    return sorted(ids)


def _carry_entry(record: dict) -> dict | None:
    """The record's single `carry-gaps` class entry (the one `minor_close.py carry` reads)."""
    return next((c for c in (record.get("approvals") or {}).get("classes") or []
                 if isinstance(c, dict) and c.get("class") == "carry-gaps"), None)


def _carry_named(entry: dict) -> list[str]:
    return sorted({pid for pid in (normalize_gap_id(str(i)) for i in entry.get("named") or []) if pid})


def _carry_candidates(ck: ModuleType, ctx, record: dict) -> dict[str, list[GapItem]]:
    """Open items `minor_close.py carry` would move, keyed by `vX.Y#ID`.

    Mirrors the carry selection: the plan's own minor ledger, open items, all
    sections when this is the minor's last plan, otherwise only the plan's section.
    """
    repo = (record.get("approvals") or {}).get("repo") or ctx.default_repo
    state = last_plan_status(ck, ctx, ctx.version, repo)
    if state == "cannot-verify":
        raise PlanRepairRefusal("last-plan-unverified")
    ledgers, unreadable = load_ledgers(ctx.root)
    if unreadable:
        raise PlanRepairRefusal("ledger-unreadable")
    minor = minor_of(ctx.version)
    own = [l for l in ledgers if l.minor == minor and l.layout == "active"]
    if len(own) != 1 or own[0].problems:
        raise PlanRepairRefusal("source-ledger-unusable")
    token = "v{}.{}".format(*minor)
    found: dict[str, list[GapItem]] = {}
    for item in own[0].items:
        if item.state == "open" and (state == "met" or section_version(item.section) == ctx.version):
            found.setdefault(f"{token}#{item.gid}", []).append(item)
    return found


def name_gaps_page(ck: ModuleType, ctx, record: dict, ids: list[str]) -> dict:
    """The canonical page that names sensitive gaps under the record's existing `carry-gaps` class."""
    entry = _carry_entry(record)
    if entry is None:
        raise ck.Malformed("the run record does not carry carry-gaps: add it first with record add-class --class carry-gaps")
    candidates = _carry_candidates(ck, ctx, record)
    missing = [pid for pid in ids if pid not in candidates]
    if missing:
        raise ck.Malformed("not an open gap this plan would carry: " + ", ".join(missing))
    plain = [pid for pid in ids if not any(item.sensitive() for item in candidates[pid])]
    if plain:
        raise ck.Malformed("not a security or high-severity gap, so it needs no naming: " + ", ".join(plain))
    gaps = []
    for pid in ids:
        items = candidates[pid]
        reasons = sorted({reason for item in items for reason in item.sensitivity_reasons()})
        gaps.append({"id": pid, "title": _cap_text(items[0].title, 200),
                     "section": _cap_text(items[0].section, 120), "reasons": reasons})
    return {
        "action": PLAN_NAME_GAPS_ACTION,
        "scope": {"kind": "plan", "version": ctx.version, "plan": ctx.rel},
        "record_nonce": str(record.get("nonce", "")),
        "record_sha256": _record_state_sha256(record),
        "gaps": gaps,
        "already_named": _carry_named(entry),
    }


def name_gaps_render_page(ck: ModuleType, ctx, args: argparse.Namespace) -> tuple[dict, None] | int:
    """The bound page for one `record render --action name-gaps` of a one-plan run."""
    ids = _name_gap_ids(ck, args)
    try:
        record = _plan_class_record(ck, ctx, args.session)
        entry = _carry_entry(record)
        if entry is not None and set(ids) <= set(_carry_named(entry)):
            raise ck.Malformed("every requested gap is already named: " + ", ".join(ids))
        return name_gaps_page(ck, ctx, record, ids), None
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")


def cmd_record_name_gaps(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision; add exactly the displayed ids to `carry-gaps` `named`."""
    ctx = ck.Context(args.plan, ck.Budget(ck.BUDGET_SECONDS))
    ids = _name_gap_ids(ck, args)
    try:
        record = _plan_class_record(ck, ctx, args.session)
        entry = _carry_entry(record)
        if entry is not None and set(ids) <= set(_carry_named(entry)):
            print(f"ALREADY NAMED {', '.join(ids)} plan {ctx.version}")
            return 0
        page = name_gaps_page(ck, ctx, record, ids)
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")
    consumed = ck._consume(ctx, PLAN_NAME_GAPS_ACTION, page, args.session, args.text, record["session_id"])
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    entry = _carry_entry(record)
    entry["named"] = sorted({*_carry_named(entry), *ids})
    entry.setdefault("named_rounds", []).append({
        "at": ck._now(),
        "ids": ids,
        "page": page,
        "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
        "round_nonce": pending["nonce"],
        "rendered_at": pending["rendered_at"],
        "authorization_context": pending.get("capture"),
        "text": approval_binding.pasted(pending),
    })
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = ck._sign(
        record, ck._secret(create=False) or b"",
        minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL, execution_protocol=ck.MINOR_EXECUTION_PROTOCOL)
    ck._write_record(ctx.record_path(), record)
    state = ck.load_record(ctx, args.session)
    if state.record is None or state.forced == ck.TAMPERED:
        print("named gaps written but the record does not verify", file=sys.stderr)
        return ck._blocked("record-tampered")
    print(f"NAMED {', '.join(ids)} plan {ctx.version}")
    return 0


# --------------------------------------------------------------------------- run rebind
#
# `record rebind` moves a one-plan run record to the session that genuinely captured the
# rendered decision and, when the owner asks, to a new source branch with a mapped start
# commit. It keeps every approval, blocker, pause, plan amendment, nonce, creation time and
# cleanup scope as saved, appends one signed `rebinds` entry plus one `continuations` entry,
# and never deletes a record (completion contract, "Run rebind").

REBIND_PROTOCOL = 1
PLAN_REBIND_ACTION = "rebind"
REBIND_MAX_ENTRIES = 32
REBIND_SCAN_CAP = 200_000
REBIND_REPLAY_CAP = 5_000
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
_RETIRED_STAMP_RE = re.compile(r"^[0-9a-f]{64}\.(\d{9,12})\.[0-9a-f]{16}\.json\Z")
_REBIND_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,200}\.json\Z")
_BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}\Z")
_REF_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/@-]{0,199}\Z")
_REBIND_KINDS = ("session", "branch", "start", "branch+start")
REBIND_CANDIDATE_CAP = 64
_REBIND_PROTECTED_BRANCHES = frozenset({"main", "master", "develop", "trunk"})
_REBIND_ENTRY_FIELDS = {
    "index", "at", "kind", "continuation_index", "page_sha256", "from_session", "to_session",
    "source_branch", "from_source_branch", "start", "source", "displaced", "moved", "replay",
}
_REBIND_START_FIELDS = {"original", "mapped", "proof", "start_tree", "anchor_branch", "anchor_tip", "candidates"}
_REBIND_PAGE_START_FIELDS = _REBIND_START_FIELDS - {"anchor_tip"}
REBIND_TWIN_PAIR_CAP = 256
_REBIND_TWIN_FIELDS = {"merge", "second_parent", "pairs"}
_REBIND_PAIR_FIELDS = {"old", "new", "tree"}


def _rb_start_fields(proof: object, *, page_form: bool) -> set[str]:
    """Fields of a start mapping: a merge-twin proof carries one more, `twin`, with its commit evidence."""
    fields = _REBIND_PAGE_START_FIELDS if page_form else _REBIND_START_FIELDS
    return fields | {"twin"} if proof == "merge-twin" else set(fields)


class RebindRefusal(Exception):
    """A rebind that must not proceed, reported as a fixed reason id."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _rb_git(ctx, *args: str) -> tuple[int, str]:
    return ctx.run([ctx.git, "-C", str(ctx.root), *args])


def _rb_commit(ctx, spec: str) -> str | None:
    rc, out = _rb_git(ctx, "rev-parse", "--verify", "-q", spec + "^{commit}")
    if rc == -1:
        raise RebindRefusal("rebind-proof-unavailable")
    out = out.strip()
    return out if rc == 0 and _COMMIT_RE.match(out) else None


def _rb_tree(ctx, commit: str) -> str:
    rc, out = _rb_git(ctx, "rev-parse", "--verify", "-q", commit + "^{tree}")
    if rc != 0 or not _COMMIT_RE.match(out.strip()):
        raise RebindRefusal("rebind-proof-unavailable")
    return out.strip()


def _rb_is_ancestor(ctx, older: str, newer: str) -> bool:
    rc, _ = _rb_git(ctx, "merge-base", "--is-ancestor", older, newer)
    if rc == -1:
        raise RebindRefusal("rebind-proof-unavailable")
    return rc == 0


def _rb_target(record: dict) -> str:
    target = (record.get("approvals") or {}).get("target_branch") or "develop"
    if not isinstance(target, str) or not _BRANCH_NAME_RE.match(target):
        raise RebindRefusal("rebind-target-invalid")
    return target


_ANCHOR_ENV_KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "SystemRoot", "WINDIR", "COMSPEC", "HOME", "USERPROFILE",
                    "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "APPDATA", "SSH_AUTH_SOCK")


@contextmanager
def _rb_scratch(ck: ModuleType) -> Iterator[tuple[Path, dict[str, str]]]:
    """A private working folder for one git query, and the environment that pins git inside it.

    The folder is made under the runs directory (owner-only), never under the caller's TEMP or TMP,
    which can lie inside a repository whose config would otherwise apply. `GIT_DIR` names an empty
    bare repository inside it and `GIT_CEILING_DIRECTORIES` stops any upward discovery, so no
    enclosing repository's configuration is read.
    """
    import tempfile

    root = ck._runs_dir() / "anchor-tmp"
    root.mkdir(parents=True, exist_ok=True)
    ck._restrict(root, directory=True)
    with tempfile.TemporaryDirectory(prefix="q-", dir=root) as tmp:
        scratch = Path(tmp)
        gitdir = scratch / "empty.git"
        (gitdir / "objects").mkdir(parents=True)
        (gitdir / "refs").mkdir()
        (gitdir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        yield scratch, {"GIT_DIR": str(gitdir), "GIT_CEILING_DIRECTORIES": str(scratch.parent),
                        "TEMP": tmp, "TMP": tmp, "TMPDIR": tmp}


def _rb_scope_matches(scope: str, url: str) -> bool:
    """True when a `credential.<scope>.helper` key applies to `url`: same scheme and host (and port, when named)."""
    from urllib.parse import urlsplit

    wanted, given = urlsplit(url), urlsplit(scope)
    return bool(given.scheme and given.hostname) and given.scheme == wanted.scheme and given.hostname == wanted.hostname \
        and given.port in (None, wanted.port) and (not given.path.strip("/") or wanted.path.startswith(given.path))


def _rb_credential_entries(ck: ModuleType, ctx, url: str) -> list[tuple[str, str]]:
    """The caller's credential helpers that apply to `url`, in order, as (scope, helper) pairs.

    Only `credential.helper` and `credential.<url>.helper` keys are read (system and global
    configuration, never the repository's), and only those whose scope covers the signed URL's host.
    A helper can supply a user name and a login phrase but cannot change the URL, and TLS still
    authenticates the host, so these are the one kind of configuration safe to keep.
    """
    import subprocess

    with _rb_scratch(ck) as (scratch, pin):
        try:
            proc = subprocess.run(
                [ctx.git, "config", "-z", "--get-regexp", r"^credential\..*helper$"], cwd=scratch,
                env={**ck._env(), **pin}, capture_output=True, text=True, check=False, encoding="utf-8",
                errors="replace", timeout=max(1.0, ctx.budget.remaining()),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            rc, out = proc.returncode, proc.stdout
        except (OSError, subprocess.TimeoutExpired):
            rc, out = -1, ""
    entries: list[tuple[str, str]] = []
    if rc != 0:
        return entries
    for item in out.split("\0"):
        key, _, value = item.partition("\n")
        key = key.strip()
        if not key.lower().startswith("credential.") or not key.lower().endswith(".helper") \
                or any(ord(ch) < 32 for ch in value):
            continue
        scope = key[len("credential."):-len(".helper")]
        if key.lower() == "credential.helper":
            entries.append(("", value))
        elif scope and _rb_scope_matches(scope, url):
            entries.append((scope, value))
    return entries


def _rb_credential_config_text(entries: list[tuple[str, str]]) -> str:
    """A git config holding nothing but the given credential helpers."""
    def quote(text: str) -> str:
        return text.replace("\\", "\\\\").replace('"', '\\"')

    lines: list[str] = []
    for scope, value in entries:
        lines.append(f'[credential "{quote(scope)}"]' if scope else "[credential]")
        lines.append(f'\thelper = "{quote(value)}"')
    return "\n".join(lines) + ("\n" if lines else "")


def _rb_ls_remote(ck: ModuleType, ctx, url: str, target: str) -> tuple[int, str]:
    """`git ls-remote <url> refs/heads/<target>` where no configuration can rewrite the URL.

    It runs outside every repository (no repository or worktree config), with no system config,
    none of the caller's GIT_CONFIG_* variables and a temporary global config that holds only the
    caller's credential helpers for this host, so no insteadOf, pushInsteadOf, url.*, http.*,
    core.sshCommand or injected rule can send the query to another repository or change how it
    connects. Only the variables git needs to run (and the ssh agent socket) are passed on.
    """
    import subprocess

    entries = _rb_credential_entries(ck, ctx, url)
    with _rb_scratch(ck) as (scratch, pin):
        tmp = str(scratch)
        empty = scratch / "empty.gitconfig"
        empty.write_text("", encoding="utf-8")
        isolated = scratch / "credentials.gitconfig"
        isolated.write_text(_rb_credential_config_text(entries), encoding="utf-8")
        env = {name: os.environ[name] for name in _ANCHOR_ENV_KEEP if name in os.environ}
        env.update(pin)
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_SYSTEM=str(empty), GIT_CONFIG_GLOBAL=str(isolated),
                   XDG_CONFIG_HOME=tmp, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="echo")
        try:
            proc = subprocess.run(
                [ctx.git, "ls-remote", "--", url, f"refs/heads/{target}"], cwd=tmp, env=env, capture_output=True,
                text=True, check=False, encoding="utf-8", errors="replace",
                timeout=max(1.0, ctx.budget.remaining()), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return -1, ""
    return proc.returncode, proc.stdout


def _rb_remote_tip(ck: ModuleType, ctx, record: dict, target: str) -> str:
    """The live tip of the target branch at the APPROVED push URL, required in the local object store.

    The query goes to the signed `approvals.push_remote_url` (the route `verify_push_route` verified),
    never to `origin`'s fetch URL and never through `gh`, whose configuration a caller can redirect.
    """
    url = str((record.get("approvals") or {}).get("push_remote_url") or "")
    if not url or url != ctx.push_remote_url:
        raise RebindRefusal("rebind-remote-mismatch")
    rc, out = _rb_ls_remote(ck, ctx, url, target)
    tip = None
    if rc == 0:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1] == f"refs/heads/{target}" and _COMMIT_RE.match(parts[0]):
                tip = parts[0]
                break
    if tip is None:
        raise RebindRefusal("rebind-anchor-unavailable")
    if _rb_commit(ctx, tip) is None:
        raise RebindRefusal("rebind-anchor-not-fetched")
    return tip


def _rb_chain(ctx, *range_args: str) -> list[dict]:
    """Commits of a range, oldest first, with parents and raw per-commit file changes."""
    rc, out = _rb_git(ctx, "log", "--reverse", "--topo-order", "--no-renames", "--raw", "-r",
                      "--format=commit %H %P", *range_args)
    if rc != 0:
        raise RebindRefusal("rebind-proof-unavailable")
    rows: list[dict] = []
    for line in out.splitlines():
        if line.startswith("commit "):
            parts = line.split()
            rows.append({"id": parts[1], "parents": parts[2:], "raw": []})
            if len(rows) > REBIND_REPLAY_CAP + 1:
                raise RebindRefusal("rebind-replay-too-large")
        elif line.startswith(":") and rows:
            rows[-1]["raw"].append(line)
    return rows


def _rb_replay(ctx, start: str, mapped: str, head: str, replay_of: str) -> dict:
    """Exact per-commit replay evidence: the old commits after `start` against the new ones after `mapped`."""
    old = _rb_commit(ctx, replay_of)
    if old is None:
        raise RebindRefusal("rebind-replay-unavailable")
    if not _rb_is_ancestor(ctx, start, old):
        raise RebindRefusal("rebind-replay-mismatch")
    old_rows = _rb_chain(ctx, f"{start}..{old}")
    previous = start
    for row in old_rows:
        if row["parents"] != [previous]:
            raise RebindRefusal("rebind-replay-nonlinear")
        previous = row["id"]
    new_rows = _rb_chain(ctx, "--ancestry-path", f"{mapped}..{head}")
    if len(new_rows) < len(old_rows):
        raise RebindRefusal("rebind-replay-mismatch")
    previous = mapped
    for old_row, new_row in zip(old_rows, new_rows):
        if new_row["parents"] != [previous]:
            raise RebindRefusal("rebind-replay-nonlinear")
        if new_row["raw"] != old_row["raw"]:
            raise RebindRefusal("rebind-replay-mismatch")
        previous = new_row["id"]
    return {"old_tip": old, "commits": len(old_rows), "final_tree_equal": _rb_tree(ctx, old) == _rb_tree(ctx, previous)}


def _rb_develop_rows(ctx, head: str, tip: str) -> list[list[str]]:
    """`[commit, tree]` for every commit that is an ancestor of both HEAD and the target's remote tip."""
    rc, out = _rb_git(ctx, "merge-base", "--all", head, tip)
    bases = out.split()
    if rc != 0 or not bases:
        raise RebindRefusal("rebind-unrelated-history")
    rc, out = _rb_git(ctx, "log", "--format=%H %T", "--topo-order", f"--max-count={REBIND_SCAN_CAP + 1}", *bases)
    if rc != 0:
        raise RebindRefusal("rebind-proof-unavailable")
    rows = [line.split() for line in out.splitlines() if line.strip()]
    if len(rows) > REBIND_SCAN_CAP:
        raise RebindRefusal("rebind-history-too-large")
    return rows


def _rb_tree_chain(ctx, *range_args: str) -> list[dict]:
    """Commits of a range, oldest first, as `{id, tree, parents}`."""
    rc, out = _rb_git(ctx, "log", "--reverse", "--topo-order", "--format=%H %T %P", *range_args)
    if rc != 0:
        raise RebindRefusal("rebind-proof-unavailable")
    rows = [{"id": p[0], "tree": p[1], "parents": p[2:]} for p in (line.split() for line in out.splitlines()) if len(p) >= 2]
    if len(rows) > REBIND_REPLAY_CAP:
        raise RebindRefusal("rebind-replay-too-large")
    return rows


def _rb_merge_twin(ctx, start: str, head: str, replay_of: str, develop_rows: list[list[str]]) -> dict | None:
    """Second proof kind, tried only when no commit on the target has the saved start's tree.

    The old branch (`replay_of`) holds, on its first-parent line from the saved start, exactly one
    merge M. M's second parent D has an exact-tree twin D' on the target (an ancestor of HEAD and of
    the target's remote tip, found through the same anchor as the equal-tree proof). The new history
    after D' must be linear and tree-for-tree identical to the old first-parent history from M on:
    the first commit has exactly M's tree, the next ones those of the old commits after M, in order,
    ending at the old tip's tree; later commits are new work. Returns None when the old branch has no
    merge (the proof does not apply); every other failure is a named refusal and nothing is guessed.
    """
    old = _rb_commit(ctx, replay_of)
    if old is None:
        raise RebindRefusal("rebind-replay-unavailable")
    if not _rb_is_ancestor(ctx, start, old):
        raise RebindRefusal("rebind-replay-mismatch")
    rc, out = _rb_git(ctx, "rev-list", "--first-parent", "--reverse", "--parents", f"{start}..{old}")
    if rc != 0:
        raise RebindRefusal("rebind-proof-unavailable")
    spine = [line.split() for line in out.splitlines() if line.strip()]
    if len(spine) > REBIND_REPLAY_CAP:
        raise RebindRefusal("rebind-replay-too-large")
    previous = start
    for row in spine:
        if len(row) < 2 or row[1] != previous:
            raise RebindRefusal("rebind-replay-nonlinear")
        previous = row[0]
    merges = [i for i, row in enumerate(spine) if len(row) > 2]
    if not merges:
        return None
    if len(merges) > 1 or len(spine[merges[0]]) != 3:
        raise RebindRefusal("rebind-twin-merge-ambiguous")
    after = spine[merges[0]:]
    if any(len(row) != 2 for row in after[1:]):
        raise RebindRefusal("rebind-replay-nonlinear")
    merge, second = after[0][0], after[0][2]
    if _rb_commit(ctx, second) is None:
        raise RebindRefusal("rebind-twin-unavailable")
    second_tree = _rb_tree(ctx, second)
    twins = [row[0] for row in develop_rows if len(row) == 2 and row[1] == second_tree]
    if not twins:
        raise RebindRefusal("rebind-twin-not-on-develop")
    if len(twins) != 1:
        raise RebindRefusal("rebind-twin-ambiguous")
    twin = twins[0]
    if not _rb_is_ancestor(ctx, twin, head):
        raise RebindRefusal("rebind-twin-not-on-develop")
    if len(after) > REBIND_TWIN_PAIR_CAP:
        raise RebindRefusal("rebind-replay-too-large")
    new_rows = _rb_tree_chain(ctx, "--ancestry-path", f"{twin}..{head}")
    if len(new_rows) < len(after):
        raise RebindRefusal("rebind-twin-tree-mismatch")
    pairs, previous = [], twin
    for old_commit, new_row in zip((row[0] for row in after), new_rows):
        if new_row["parents"] != [previous]:
            raise RebindRefusal("rebind-replay-nonlinear")
        if new_row["tree"] != _rb_tree(ctx, old_commit):
            raise RebindRefusal("rebind-twin-tree-mismatch")
        pairs.append({"old": old_commit, "new": new_row["id"], "tree": new_row["tree"]})
        previous = new_row["id"]
    return {"mapped": twin, "tree": second_tree,
            "twin": {"merge": merge, "second_parent": second, "pairs": pairs},
            "replay": {"old_tip": old, "commits": len(pairs), "final_tree_equal": True}}


def rebind_start_proof(ck: ModuleType, ctx, record: dict, replay_of: str | None) -> tuple[dict, dict | None]:
    """Map the signed start commit onto the current history, or refuse; see "Run rebind" in the contract.

    The mapped commit has exactly the signed start's tree and is an ancestor of HEAD and of the
    remote tip of the target branch. The latest such commit wins, which can only credit fewer tasks.
    """
    start = record.get("start_head")
    if not isinstance(start, str) or not _COMMIT_RE.match(start):
        raise RebindRefusal("rebind-start-invalid")
    rc, out = _rb_git(ctx, "rev-parse", "--is-shallow-repository")
    if rc != 0:
        raise RebindRefusal("rebind-proof-unavailable")
    if out.strip() == "true":
        raise RebindRefusal("rebind-shallow-repository")
    head = _rb_commit(ctx, "HEAD")
    if head is None:
        raise RebindRefusal("rebind-proof-unavailable")
    target = _rb_target(record)
    have_start = _rb_commit(ctx, start) is not None
    if have_start and _rb_is_ancestor(ctx, start, head):
        proof = {"original": start, "mapped": start, "proof": "identity", "start_tree": _rb_tree(ctx, start),
                 "anchor_branch": target, "anchor_tip": None, "candidates": 1}
    else:
        if not have_start:
            raise RebindRefusal("rebind-start-unavailable")
        tree = _rb_tree(ctx, start)
        tip = _rb_remote_tip(ck, ctx, record, target)
        rows = _rb_develop_rows(ctx, head, tip)
        found = [row[0] for row in rows if len(row) == 2 and row[1] == tree]
        if not found:
            twin = _rb_merge_twin(ctx, start, head, replay_of, rows) if replay_of else None
            if twin is None:
                raise RebindRefusal("rebind-start-unproven")
            return {"original": start, "mapped": twin["mapped"], "proof": "merge-twin", "start_tree": twin["tree"],
                    "anchor_branch": target, "anchor_tip": tip, "candidates": 1,
                    "twin": twin["twin"]}, twin["replay"]
        mapped = found[0]
        # The newest match must be a descendant of every other match (topological order puts a unique
        # maximum first); parallel baselines with no common descendant are not guessed between.
        if len(found) > REBIND_CANDIDATE_CAP or any(not _rb_is_ancestor(ctx, other, mapped) for other in found[1:]):
            raise RebindRefusal("rebind-start-ambiguous")
        if not _rb_is_ancestor(ctx, mapped, head) or _rb_tree(ctx, mapped) != tree:
            raise RebindRefusal("rebind-start-unproven")
        proof = {"original": start, "mapped": mapped, "proof": "equal-tree", "start_tree": tree,
                 "anchor_branch": target, "anchor_tip": tip, "candidates": len(found)}
    replay = _rb_replay(ctx, start, proof["mapped"], head, replay_of) if replay_of else None
    return proof, replay


def _rb_head_branch(ctx) -> str | None:
    rc, out = _rb_git(ctx, "symbolic-ref", "--short", "-q", "HEAD")
    if rc == -1:
        raise RebindRefusal("rebind-proof-unavailable")
    return out.strip() or None if rc == 0 else None


def _rb_names(value: object, key: str, out: set[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _rb_names(v, k, out)
    elif isinstance(value, list):
        for v in value:
            _rb_names(v, key, out)
    elif isinstance(value, str) and key == "source_branch" and value:
        out.add(value)


def _rb_effective_branch(record: dict) -> str | None:
    for entry in reversed(record.get("rebinds") or []):
        if isinstance(entry, dict) and isinstance(entry.get("source_branch"), str) and entry["source_branch"]:
            return entry["source_branch"]
    return (record.get("approvals") or {}).get("source_branch")


def _rb_fold(name: str) -> str:
    """Compare branch names the way a user would: without a leading refs/heads/ or heads/, case-insensitively."""
    for prefix in ("refs/heads/", "heads/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name.casefold()


def _rb_check_branch(ck: ModuleType, ctx, record: dict, branch: str, exempt: set[str]) -> None:
    """A branch change re-targets the saved approvals, so it is held to tight limits."""
    approvals = record.get("approvals") or {}
    if not approval_page.BRANCH_RE.match(branch):
        raise RebindRefusal("rebind-branch-invalid")
    rc, out = _rb_git(ctx, "check-ref-format", "--branch", branch)
    if rc == -1:
        raise RebindRefusal("rebind-proof-unavailable")
    if rc != 0 or out.strip() != branch:
        raise RebindRefusal("rebind-branch-invalid")
    folded = _rb_fold(branch)
    protected = {_rb_fold(name) for name in _REBIND_PROTECTED_BRANCHES | {_rb_target(record)}}
    protected |= {_rb_fold(name) for name in (approvals.get("tag"), approvals.get("release_version")) if isinstance(name, str)}
    rc, _ = _rb_git(ctx, "show-ref", "--verify", "-q", f"refs/tags/{branch}")
    if rc not in (0, 1):
        raise RebindRefusal("rebind-proof-unavailable")
    if folded in protected or rc == 0:
        raise RebindRefusal("rebind-branch-protected")
    if _rb_head_branch(ctx) != branch:
        raise RebindRefusal("rebind-branch-not-checked-out")
    runs = ck._runs_dir()
    for path in sorted(runs.glob("*.json")) if runs.is_dir() else []:
        if path.name.endswith(".gate.json") or str(path.resolve()) in exempt:
            continue
        try:
            other = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        if not isinstance(other, dict) or other.get("completed"):
            continue
        names: set[str] = set()
        _rb_names(other, "", names)
        if branch in names:
            raise RebindRefusal("rebind-branch-claimed")


@dataclass
class _RebindCandidate:
    kind: str
    path: Path
    record: dict
    raw: bytes

    def completed(self) -> bool:
        return bool(self.record.get("completed"))


def _rb_candidates(ck: ModuleType, ctx) -> list[_RebindCandidate]:
    """Every schema-1 record of this plan and repository, live or retired, wherever its key points."""
    runs = ck._runs_dir()
    rels = {ctx.rel, *ck.archived_plan_origins(ctx.rel)}
    found: list[_RebindCandidate] = []
    for kind, directory in (("live", runs), ("retired", runs / "retired")):
        if not directory.is_dir() or ck._private_reparse(directory):
            continue
        for path in sorted(directory.glob("*.json")):
            if path.name.endswith(".gate.json") or path.is_symlink():
                continue
            try:
                raw = path.read_bytes()
                record = json.loads(raw)
            except (OSError, ValueError, UnicodeDecodeError):
                continue
            signed_plan = (record.get("approvals") or {}).get("plan") if isinstance(record, dict) else None
            if (isinstance(record, dict) and record.get("schema") == ck.SCHEMA and signed_plan in rels
                    and str(record.get("repo") or "").lower() == ctx.key_repo.lower()):
                found.append(_RebindCandidate(kind, path, record, raw))
    return found


def _rb_signed(ck: ModuleType, ctx, record: dict) -> bool:
    key = ck._secret(create=False)
    if key is None:
        return False
    try:
        if not hmac.compare_digest(str(record.get("approvals_hmac", "")), ck._sign(
                record, key, minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL, execution_protocol=ck.MINOR_EXECUTION_PROTOCOL)):
            return False
        if "plan_amendments" in record and not plan_amendments_valid(ck, ctx, record):
            return False
        return ("rebinds" not in record and not has_rebind_continuation(record)) or rebinds_valid(ck, ctx, record)
    except ObservationUnavailable as exc:
        raise RebindRefusal("rebind-proof-unavailable") from exc
    except (ck.Malformed, ValueError, TypeError, KeyError, AttributeError):
        return False


def _rb_listing(ck: ModuleType, ctx, candidates: list[_RebindCandidate]) -> None:
    for cand in candidates:
        print("candidate {} {} session {} nonce {} completed {} signed {}".format(
            cand.kind, cand.path.name, str(cand.record.get("session_id", ""))[:8], str(cand.record.get("nonce", ""))[:8],
            "yes" if cand.completed() else "no", "yes" if _rb_signed(ck, ctx, cand.record) else "no"))


def _rb_select(ck: ModuleType, ctx, candidates: list[_RebindCandidate], name: str | None) -> _RebindCandidate:
    if name is not None:
        if not _REBIND_NAME_RE.match(name):
            raise RebindRefusal("rebind-source-missing")
        chosen = [c for c in candidates if c.path.name == name]
    else:
        chosen = [c for c in candidates if c.kind == "live"]
    if len(chosen) == 1:
        return chosen[0]
    if candidates:
        _rb_listing(ck, ctx, candidates)
    raise RebindRefusal("rebind-source-ambiguous" if candidates and (name is None or len(chosen) > 1) else "rebind-source-missing")


def _rb_extends(newer: dict, older: dict) -> bool:
    """True when `newer` carries every history entry of `older` and at least one more."""
    grew = False
    for name in ("continuations", "rebinds", "plan_amendments"):
        old, new = older.get(name) or [], newer.get(name) or []
        if not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old:
            return False
        grew = grew or len(new) > len(old)
    old, new = (older.get("approvals") or {}).get("classes") or [], (newer.get("approvals") or {}).get("classes") or []
    if not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old:
        return False
    return grew or len(new) > len(old)


def _rb_nonce_conflicts(ck: ModuleType, cand: _RebindCandidate, candidates: list[_RebindCandidate]) -> None:
    for other in candidates:
        if other.path == cand.path or other.record.get("nonce") != cand.record.get("nonce"):
            continue
        if other.completed():
            raise RebindRefusal("rebind-nonce-completed")
        if other.kind == "live":
            raise RebindRefusal("rebind-nonce-live-elsewhere")
        if _rb_extends(other.record, cand.record):
            raise RebindRefusal("rebind-source-superseded")


def _rb_newer(cand: _RebindCandidate, candidates: list[_RebindCandidate]) -> list[_RebindCandidate]:
    """Other runs of this plan not older than the source, live or retired.

    `created` has one-second resolution, so a tie cannot show which run came first: it counts as
    newer, and so does a missing or unreadable timestamp. The guards that use this fail closed.
    """
    created = cand.record.get("created")

    def not_older(other: _RebindCandidate) -> bool:
        stamp = other.record.get("created")
        return not isinstance(stamp, str) or not isinstance(created, str) or stamp >= created

    return [other for other in candidates if other.path != cand.path
            and other.record.get("nonce") != cand.record.get("nonce") and not_older(other)]


def _rb_newer_state(newer: list[_RebindCandidate]) -> dict | None:
    if not newer:
        return None
    return {"completed": any(o.completed() for o in newer), "paused": any(bool(o.record.get("pause")) for o in newer),
            "open_blockers": sum(1 for o in newer for b in o.record.get("blockers", []) if isinstance(b, dict) and b.get("open"))}


def _rb_target_plan(ck: ModuleType, ctx, cand: _RebindCandidate, session: str) -> tuple[Path, dict | None]:
    """Where the new record goes, and the newer record there that the same decision moves aside."""
    target = ctx.record_paths()[0]
    if not target.exists() or target.resolve() == cand.path.resolve():
        return target, None
    try:
        raw = target.read_bytes()
        occupant = json.loads(raw)
    except (OSError, ValueError, UnicodeDecodeError):
        raise RebindRefusal("rebind-target-occupied") from None
    if not isinstance(occupant, dict) or occupant.get("schema") != ck.SCHEMA:
        raise RebindRefusal("rebind-target-occupied")
    if ck.lock_live(target):
        raise RebindRefusal("rebind-source-locked")
    if occupant.get("completed"):
        raise RebindRefusal("rebind-target-occupied")  # a finished run is never displaced
    if session == "auto":
        raise RebindRefusal("rebind-session-required")
    if occupant.get("session_id") != session:
        raise RebindRefusal("rebind-target-occupied")
    return target, {"path": target, "nonce": str(occupant.get("nonce", "")), "sha256": hashlib.sha256(raw).hexdigest()}


def _rb_prepare(ck: ModuleType, ctx, args: argparse.Namespace) -> dict:
    session = args.session
    candidates = _rb_candidates(ck, ctx)
    cand = _rb_select(ck, ctx, candidates, getattr(args, "source", None))
    record = cand.record
    if not _rb_signed(ck, ctx, record):
        raise PlanRecordTampered
    if cand.completed():
        raise RebindRefusal("rebind-source-completed")
    approvals = record.get("approvals")
    if (not isinstance(approvals, dict) or approvals.get("push_remote_url") != ctx.push_remote_url
            or str(approvals.get("repo") or "").lower() != ctx.key_repo.lower()):
        raise RebindRefusal("rebind-remote-mismatch")
    for name in ("release_version", "tag"):
        if name in approvals and approvals[name] != ctx.version:
            raise RebindRefusal("rebind-scope-mismatch")
    if ck.lock_live(cand.path):
        raise RebindRefusal("rebind-source-locked")
    _rb_nonce_conflicts(ck, cand, candidates)
    newer = _rb_newer(cand, candidates)
    if any(other.completed() for other in newer):
        raise RebindRefusal("rebind-plan-completed")  # a finished run is never reopened by an older one
    target, displaced = _rb_target_plan(ck, ctx, cand, session)
    effective = _rb_effective_branch(record)
    requested = getattr(args, "branch", None)
    branch_to = requested if requested else effective
    exempt = {str(cand.path.resolve())} | ({str(displaced["path"].resolve())} if displaced else set())
    if requested and requested != effective:
        _rb_check_branch(ck, ctx, record, requested, exempt)
    replay_of = getattr(args, "replay_of", None)
    if replay_of is not None and not _REF_NAME_RE.match(replay_of):
        raise RebindRefusal("rebind-replay-unavailable")
    start = replay = None
    if (requested and requested != effective) or replay_of or getattr(args, "map_start", False):
        status, pushed, _reason = ck.repo_host.verify_push_route(
            ctx.root, ctx.push_remote_url, git=ctx.git, run=ctx.run, branch=str(branch_to or ""))
        if status != "met" or str(pushed or "").lower() != str(approvals.get("repo") or "").lower():
            raise RebindRefusal("rebind-remote-mismatch")
        start, replay = rebind_start_proof(ck, ctx, record, replay_of)
    page = {
        "action": PLAN_REBIND_ACTION,
        "scope": {"kind": "plan", "version": ctx.version, "plan": ctx.rel},
        "record_nonce": str(record.get("nonce", "")),
        "record_sha256": _record_state_sha256(record),
        "rebind_index": len(record.get("rebinds", [])),
        "from_session": str(record.get("session_id", "")),
        "source": {"kind": cand.kind, "file": cand.path.name,
                   **({"sha256": hashlib.sha256(cand.raw).hexdigest(),
                       "retired_at": int(m.group(1)) if (m := _RETIRED_STAMP_RE.match(cand.path.name)) else None}
                      if cand.kind == "retired" else {})},
        "displaces": {"nonce": displaced["nonce"], "sha256": displaced["sha256"]} if displaced else None,
        "repo": str(approvals.get("repo")),
        "push_remote_url": str(approvals.get("push_remote_url")),
        "classes": _record_classes(record),
        "branch": {"from": str(effective or ""), "to": str(branch_to or ""), "target": _rb_target(record)},
        "start": {k: v for k, v in start.items() if k != "anchor_tip"} if start else None,
        "replay": replay,
        "plan_state": {"matches_current": bool(ctx.plan_hash_matches(record.get("plan_sha256")))},
        "source_state": {"paused": bool(record.get("pause")),
                         "open_blockers": sum(1 for b in record.get("blockers", []) if isinstance(b, dict) and b.get("open")),
                         "newer_record": bool(newer), "newer_state": _rb_newer_state(newer)},
        "moved": {"repo_root": {"from": str(record.get("repo_root", "")), "to": str(ctx.root)},
                  "plan": {"from": str(approvals.get("plan") or record.get("plan", "")), "to": ctx.rel}},
    }
    return {"cand": cand, "record": record, "page": page, "target": target, "displaced": displaced,
            "start": start, "replay": replay, "branch_to": branch_to, "effective": effective}


def rebind_render_page(ck: ModuleType, ctx, args: argparse.Namespace) -> tuple[dict, None] | int:
    """The bound page for one `record render --action rebind`."""
    try:
        return _rb_prepare(ck, ctx, args)["page"], None
    except RebindRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")


def _rb_preview(ctx, prep: dict) -> list[str]:
    page, cand, record = prep["page"], prep["cand"], prep["record"]
    start, replay = prep["start"], prep["replay"]
    lines = [
        f"rebind-preview {ctx.rel}",
        "source {} {} sha256 {} nonce {} verified yes".format(
            cand.kind, cand.path.name, hashlib.sha256(cand.raw).hexdigest()[:12], str(record.get("nonce", ""))[:8]),
        f"session {str(record.get('session_id', ''))[:12]} -> <the session that captures the paste>",
        (f"branch {prep['effective']} -> {prep['branch_to']}" if prep["branch_to"] != prep["effective"]
         else f"branch unchanged ({prep['effective']})"),
    ]
    if start is None:
        lines.append("start unchanged (not mapped)")
    else:
        lines.append("start {} -> {} proof {} candidates {} anchor {}{}".format(
            start["original"][:12], start["mapped"][:12], start["proof"], start["candidates"], start["anchor_branch"],
            f"@{start['anchor_tip'][:12]}" if start["anchor_tip"] else ""))
    if start is not None and start["proof"] == "merge-twin":
        twin = start["twin"]
        lines.append("merge-twin merge {} second-parent {} twin {}".format(
            twin["merge"][:12], twin["second_parent"][:12], start["mapped"][:12]))
        lines.extend("merge-twin pair {} -> {} tree {}".format(p["old"][:12], p["new"][:12], p["tree"][:12])
                     for p in twin["pairs"])
    if replay is not None:
        lines.append("replay {} commits identical, final trees {}".format(
            replay["commits"], "equal" if replay["final_tree_equal"] else "differ"))
    displaced = prep["displaced"]
    lines.append("displaces " + (f"{displaced['nonce'][:8]} sha256 {displaced['sha256'][:12]} (moved to the retired folder)" if displaced else "none"))
    for name in ("repo_root", "plan"):
        move = page["moved"][name]
        lines.append(f"unsigned-move {name} {move['from']} -> {move['to']}")
    state = page["source_state"]
    lines.append("source-state paused {}, open blockers {}, newer record {}".format(
        "yes" if state["paused"] else "no", state["open_blockers"], "yes" if state["newer_record"] else "no"))
    lines.append("plan-state matches-current " + ("yes" if page["plan_state"]["matches_current"] else "no (run record amend-plan after the rebind)"))
    lines.append("source-file " + ("kept in place (never moved or deleted)" if cand.kind == "retired" else
                                   "kept (moved to the retired folder if its path differs from the target)"))
    lines.append("unchanged approvals nonce created cleanup blockers pause plan_amendments start_head")
    lines.append("DRY RUN: nothing written")
    return lines


def _rb_unchanged(prep: dict) -> bool:
    """The source, the displaced record and the target slot are exactly as the decision was prepared."""
    try:
        if hashlib.sha256(prep["cand"].path.read_bytes()).hexdigest() != hashlib.sha256(prep["cand"].raw).hexdigest():
            return False
        displaced, target = prep["displaced"], prep["target"]
        if displaced is not None:
            return hashlib.sha256(displaced["path"].read_bytes()).hexdigest() == displaced["sha256"]
        return not target.exists() or target.resolve() == prep["cand"].path.resolve()
    except OSError:
        return False


def _rb_verify_written(ck: ModuleType, ctx, path: Path) -> bool:
    record = ck.read_record(ctx, path)
    return isinstance(record, dict) and _rb_signed(ck, ctx, record)


def cmd_record_rebind(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision; write the rebound record, never deleting any record."""
    ctx = ck.Context(args.plan, ck.Budget(ck.BUDGET_SECONDS))
    try:
        prep = _rb_prepare(ck, ctx, args)
    except RebindRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")
    if args.dry_run:
        for line in _rb_preview(ctx, prep):
            print(line)
        return 0
    page, record, cand, displaced = prep["page"], prep["record"], prep["cand"], prep["displaced"]
    consumed = ck._consume(ctx, PLAN_REBIND_ACTION, page, args.session, args.text, None)
    if isinstance(consumed, int):
        return consumed
    pending, session = consumed
    if not _rb_unchanged(prep):
        return ck._refused("rebind-source-changed")
    new = copy.deepcopy(record)
    approval_binding.append_continuation(new, pending, session, retain_hook=True)
    continuation_index = len(new["continuations"]) - 1
    start = prep["start"]
    branch_changed = prep["branch_to"] != prep["effective"]
    start_changed = bool(start) and start["mapped"] != start["original"]
    new["session_id"] = session
    new["repo_root"], new["worktree"], new["plan"] = str(ctx.root), str(ctx.root), ctx.rel
    new["remote_url"] = ctx.remote_url
    entry = {
        "index": len(record.get("rebinds", [])),
        "at": ck._now(),
        "kind": ("branch+start" if branch_changed and start_changed else "branch" if branch_changed
                 else "start" if start_changed else "session"),
        "continuation_index": continuation_index,
        "page_sha256": hashlib.sha256(approval_binding.canonical(pending["page"])).hexdigest(),
        "from_session": str(record.get("session_id", "")),
        "to_session": session,
        "source_branch": str(prep["branch_to"] or ""),
        "from_source_branch": str(prep["effective"] or ""),
        "start": start,
        "source": page["source"],
        "displaced": page["displaces"],
        "moved": page["moved"],
        "replay": prep["replay"],
    }
    new.setdefault("rebinds", []).append(entry)
    approval_binding.retain_transcript_decision(new, pending)
    new["approvals_hmac"] = ck._sign(new, ck._secret(create=False) or b"",
                                      minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL, execution_protocol=ck.MINOR_EXECUTION_PROTOCOL)
    staged = prep["target"].with_name(prep["target"].stem + ".rebind.new")
    keep_staged = False
    try:
        ck._write_record(staged, new, lineage=record)
        if not _rb_verify_written(ck, ctx, staged):
            print("rebind could not be verified; nothing was changed", file=sys.stderr)
            return ck._blocked("record-tampered")
        if not _rb_unchanged(prep):
            return ck._refused("rebind-source-changed")
        if displaced is not None:
            ck._retire(displaced["path"])
            keep_staged = True  # from here a failure must not lose the only copy of the rebound record
        try:
            ck._replace_record(staged, prep["target"])
        except OSError as exc:
            print(f"rebind staged at {staged} but could not be moved into place ({exc.__class__.__name__}); "
                  "the displaced record is under the retired folder", file=sys.stderr)
            return ck._refused("rebind-write-failed")
        keep_staged = False
    finally:
        if not keep_staged:
            staged.unlink(missing_ok=True)
    if cand.kind == "live" and cand.path.resolve() != prep["target"].resolve():
        ck._retire(cand.path)
    print(f"REBOUND plan {ctx.version} session {entry['from_session'][:12]} -> {session[:12]} kind {entry['kind']}")
    return 0


def _rb_hex(value: object, pattern: re.Pattern = _COMMIT_RE) -> bool:
    return isinstance(value, str) and bool(pattern.match(value))


def _rb_start_valid(start: object, record: dict, *, page_form: bool) -> bool:
    if not isinstance(start, dict) or set(start) != _rb_start_fields(start.get("proof"), page_form=page_form):
        return False
    if (start["original"] != record.get("start_head") or not _rb_hex(start["mapped"]) or not _rb_hex(start["start_tree"])
            or start["proof"] not in ("identity", "equal-tree", "merge-twin") or not isinstance(start["anchor_branch"], str)
            or type(start["candidates"]) is not int or start["candidates"] < 1):
        return False
    if start["proof"] == "merge-twin" and (start["candidates"] != 1 or not _rb_twin_valid(start["twin"])):
        return False
    if page_form:
        return True
    tip = start["anchor_tip"]
    return (tip is None and start["proof"] == "identity" and start["mapped"] == start["original"]) or (
        _rb_hex(tip) and start["proof"] in ("equal-tree", "merge-twin"))


def _rb_twin_valid(twin: object) -> bool:
    """Shape of the merge-twin evidence; the commits themselves are proved against git when the rebind is prepared."""
    if not isinstance(twin, dict) or set(twin) != _REBIND_TWIN_FIELDS:
        return False
    pairs = twin["pairs"]
    if not (_rb_hex(twin["merge"]) and _rb_hex(twin["second_parent"]) and isinstance(pairs, list)
            and 1 <= len(pairs) <= REBIND_TWIN_PAIR_CAP):
        return False
    return all(isinstance(p, dict) and set(p) == _REBIND_PAIR_FIELDS and all(_rb_hex(p[k]) for k in _REBIND_PAIR_FIELDS)
               for p in pairs) and pairs[0]["old"] == twin["merge"]


def has_rebind_continuation(record: dict) -> bool:
    """True when a continuation carries a rebind page, so a `rebinds` history must exist and verify."""
    return any(isinstance(c, dict) and isinstance(c.get("page"), dict) and c["page"].get("action") == PLAN_REBIND_ACTION
               for c in record.get("continuations") or [])


def rebinds_valid(ck: ModuleType, ctx, record: dict) -> bool:
    """Structural check of the whole rebind chain; the environment is checked separately on each load."""
    entries, conts = record.get("rebinds"), record.get("continuations")
    if (not isinstance(entries, list) or not entries or len(entries) > REBIND_MAX_ENTRIES
            or not isinstance(conts, list) or not conts):
        return False
    branch = (record.get("approvals") or {}).get("source_branch")
    previous_to, previous_index = None, -1
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != _REBIND_ENTRY_FIELDS or entry["index"] != index:
            return False
        position = entry["continuation_index"]
        if type(position) is not int or not previous_index < position < len(conts):
            return False
        cont = conts[position]
        page = cont.get("page") if isinstance(cont, dict) else None
        if (not isinstance(page, dict) or page.get("action") != PLAN_REBIND_ACTION
                or hashlib.sha256(approval_binding.canonical(page)).hexdigest() != entry["page_sha256"]
                or cont.get("from_session") != entry["from_session"] or cont.get("to_session") != entry["to_session"]
                or page.get("record_nonce") != record.get("nonce") or page.get("rebind_index") != index
                or not isinstance(page.get("scope"), dict) or page["scope"].get("kind") != "plan"
                or (previous_to is not None and entry["from_session"] != previous_to)):
            return False
        page_branch = page.get("branch")
        if (not isinstance(page_branch, dict) or entry["from_source_branch"] != branch or page_branch.get("from") != branch
                or entry["source_branch"] != page_branch.get("to") or not entry["source_branch"]):
            return False
        start = entry["start"]
        if (start is None) != (page.get("start") is None):
            return False
        if start is not None:
            if not _rb_start_valid(start, record, page_form=False) or not _rb_start_valid(page["start"], record, page_form=True):
                return False
            if any(start[name] != page["start"][name] for name in _rb_start_fields(start["proof"], page_form=True)):
                return False
        replay = entry["replay"]
        if replay != page.get("replay") or (replay is not None and (
                not isinstance(replay, dict) or set(replay) != {"old_tip", "commits", "final_tree_equal"}
                or not _rb_hex(replay["old_tip"]) or type(replay["commits"]) is not int or replay["commits"] < 0
                or type(replay["final_tree_equal"]) is not bool or start is None)):
            return False
        if start is not None and start["proof"] == "merge-twin" and (
                replay is None or replay["old_tip"] != start["twin"]["pairs"][-1]["old"]
                or replay["commits"] != len(start["twin"]["pairs"])):
            return False
        source = entry["source"]
        if (source != page.get("source") or not isinstance(source, dict) or source.get("kind") not in ("live", "retired")
                or not isinstance(source.get("file"), str) or not _REBIND_NAME_RE.match(source["file"])
                or (source["kind"] == "retired" and not _rb_hex(source.get("sha256"), re.compile(r"^[0-9a-f]{64}\Z")))):
            return False
        displaced = entry["displaced"]
        if displaced != page.get("displaces") or (displaced is not None and (
                not isinstance(displaced, dict) or set(displaced) != {"nonce", "sha256"}
                or not isinstance(displaced["nonce"], str) or not _rb_hex(displaced["sha256"], re.compile(r"^[0-9a-f]{64}\Z")))):
            return False
        moved = entry["moved"]
        if (moved != page.get("moved") or not isinstance(moved, dict) or set(moved) != {"repo_root", "plan"}
                or any(not isinstance(row, dict) or set(row) != {"from", "to"} or not all(isinstance(v, str) for v in row.values())
                       for row in moved.values())):
            return False
        branch_changed = entry["source_branch"] != entry["from_source_branch"]
        start_changed = start is not None and start["mapped"] != start["original"]
        expected = ("branch+start" if branch_changed and start_changed else "branch" if branch_changed
                    else "start" if start_changed else "session")
        if entry["kind"] != expected or entry["kind"] not in _REBIND_KINDS:
            return False
        branch, previous_to, previous_index = entry["source_branch"], entry["to_session"], position
    rebind_positions = {i for i, cont in enumerate(conts) if isinstance(cont, dict)
                        and isinstance(cont.get("page"), dict) and cont["page"].get("action") == PLAN_REBIND_ACTION}
    return rebind_positions == {entry["continuation_index"] for entry in entries} and previous_to == record.get("session_id")


def _printable(text: str) -> str:
    return "".join(ch if ch in "\n\t" or ord(ch) >= 32 else "?" for ch in text)


def cmd_record_plan_diff(ck: ModuleType, args: argparse.Namespace) -> int:
    """Read-only: what `amend-plan` would ask to approve. It opens no signing secret and writes nothing."""
    plan_arg = args.plan
    if args.repo and not Path(plan_arg).is_absolute():
        plan_arg = str(Path(args.repo) / plan_arg)
    ctx = ck.Context(plan_arg, ck.Budget(ck.BUDGET_SECONDS))
    path = ctx.record_path()
    print(f"plan-diff {ctx.rel}")
    record = ck.read_record(ctx, path) if path.is_file() else None
    if record is None:
        print("REFUSED plan-diff-no-readable-record")
        return 1
    reasons: list[str] = []
    print(f"record {path.name} schema {record.get('schema')}")
    print(
        "session-match " + ("yes" if record.get("session_id") == args.session else "no")
    )
    print(
        "signature not-verified (this read-only preview never opens the signing secret)"
    )
    if record.get("schema") != ck.SCHEMA:
        reasons.append("plan-repair-schema-unsupported")
    if record.get("session_id") != args.session:
        reasons.append("session-mismatch")
    if "completed" in record:
        reasons.append("plan-repair-plan-completed")
    print(f"record-plan-sha256 {record.get('plan_sha256')}")
    print(f"current-plan-sha256 {ctx.plan_hash()}")
    matches = ctx.plan_hash_matches(record.get("plan_sha256"))
    print("matches-current " + ("yes" if matches else "no"))
    amendments = record.get("plan_amendments") or []
    print(f"amendments-recorded {len(amendments)}")
    if amendments and not plan_amendments_valid(ck, ctx, record):
        reasons.append("plan-amendment-chain-invalid")
    if matches:
        reasons.append("plan-amendment-nothing-to-amend")
    derived = derive_plan_amendment(ck, ctx, record)
    if derived["source"] is None:
        print("approved-text NOT FOUND in the last 200 commits of the plan path")
        reasons.append("plan-amendment-approved-text-not-found")
    else:
        print(
            f"approved-text commit {derived['source'][0]} path {derived['source'][1]}"
        )
    print(f"authority-findings ({len(derived['authority'])})")
    for finding in derived["authority"]:
        print(f"  {finding['kind']} {finding['change']} {finding['value']}")
    if derived["authority"]:
        reasons.append("plan-amendment-changes-authority")
    print(f"plan-sections-changed ({len(derived['sections'])})")
    for row in derived["sections"]:
        print(f"  {row['kind']} +{row['added']} -{row['removed']} {row['heading']}")
    tasks = derived["tasks"]
    print(
        f"task-changes added {len(tasks['added'])} removed {len(tasks['removed'])} reworded {len(tasks['reworded'])}"
        f" ticked {tasks['ticked']} unticked {tasks['unticked']}"
    )
    for row in tasks["added"]:
        print(
            f"  added {row['id']} {'checked' if row['checked'] else 'unchecked'} {row['text']}"
        )
    for row in tasks["removed"]:
        print(
            f"  removed {row['id']} {'checked' if row['checked'] else 'unchecked'} {row['text']}"
        )
    for row in tasks["reworded"]:
        print(f"  reworded {row['id']} {row['old']} => {row['new']}")
    too_large = (
        derived["overflow"]
        or len(derived["diff_text"].encode("utf-8")) > PLAN_DIFF_DISPLAY_CAP
    )
    if too_large:
        reasons.append("plan-amendment-too-large")
    verdict = (
        "amendable" if not reasons else "refused " + " ".join(dict.fromkeys(reasons))
    )
    print(f"verdict {verdict}")
    diff_text = derived["diff_text"]
    print(
        f"diff-lines {len(diff_text.splitlines())} diff-sha256 {hashlib.sha256(diff_text.encode('utf-8')).hexdigest()}"
    )
    print(
        "--- unified diff (checkboxes and the header Status value are normalized, as the integrity check does)"
    )
    sys.stdout.write(
        _printable(diff_text)
        if diff_text
        else "(no line differs after normalization)\n"
    )
    return 0 if not reasons else 1


# ----------------------------------------------------------- legacy technical blocker resolution


def _legacy_evidence(ck: ModuleType, ctx, values: object) -> list[dict]:
    """Exact repository-relative path, size and sha256 of each confirmed evidence file, or a refusal."""
    if not values:
        raise ck.Malformed("resolve-legacy-blocker needs at least one --evidence file")
    if len(values) > LEGACY_EVIDENCE_MAX_FILES:
        raise PlanRepairRefusal("legacy-evidence-too-many-files")
    rows: dict[str, dict] = {}
    for value in values:
        raw = Path(str(value))
        candidate = raw if raw.is_absolute() else ctx.root / raw
        try:
            relative = candidate.relative_to(ctx.root)
        except ValueError:
            raise PlanRepairRefusal("legacy-evidence-outside-repository") from None
        if (
            not relative.parts
            or ".." in relative.parts
            or ".git" in {part.casefold() for part in relative.parts}
        ):
            raise PlanRepairRefusal("legacy-evidence-outside-repository")
        current = ctx.root
        info = None
        for part in relative.parts:
            current = current / part
            try:
                info = current.lstat()
            except OSError:
                raise PlanRepairRefusal("legacy-evidence-unreadable") from None
            if (
                stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & 0x400
            ):
                raise PlanRepairRefusal("legacy-evidence-not-regular")
        if info is None or not stat.S_ISREG(info.st_mode):
            raise PlanRepairRefusal("legacy-evidence-not-regular")
        if info.st_size == 0 or info.st_size > LEGACY_EVIDENCE_MAX_BYTES:
            raise PlanRepairRefusal("legacy-evidence-size")
        rel = relative.as_posix()
        if _sensitive_name(rel) or _LEGACY_SENSITIVE_NAME_RE.search(relative.name):
            raise PlanRepairRefusal("legacy-evidence-sensitive")
        if not rel.casefold().startswith("reports/"):
            rc, _out = ctx.run(
                [ctx.git, "-C", str(ctx.root), "ls-files", "--error-unmatch", "--", rel]
            )
            if rc == -1:
                raise ObservationUnavailable("evidence.tracked")
            if rc != 0:
                raise PlanRepairRefusal("legacy-evidence-untracked")
        try:
            data = current.read_bytes()
        except OSError:
            raise PlanRepairRefusal("legacy-evidence-unreadable") from None
        if _LEGACY_SENSITIVE_CONTENT_RE.search(data[:1048576].decode("latin-1")):
            raise PlanRepairRefusal("legacy-evidence-sensitive")
        rows[rel] = {
            "path": rel,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    return [rows[name] for name in sorted(rows)]


def _legacy_blocker_page(
    ck: ModuleType, ctx, record: dict, index: object, evidence: object
) -> dict:
    blockers = record.get("blockers", [])
    if (
        type(index) is not int
        or not 0 <= index < len(blockers)
        or not isinstance(blockers[index], dict)
    ):
        raise ck.Malformed("no blocker at that index")
    entry = blockers[index]
    if not entry.get("open"):
        raise PlanRepairRefusal("legacy-blocker-closed")
    if entry.get("category") not in LEGACY_RESOLVABLE_CATEGORIES:
        raise PlanRepairRefusal("legacy-blocker-category-not-technical")
    request = entry.get("request")
    bindings = [
        binding
        for binding in (record.get("approvals") or {}).get(
            "condition_probe_bindings", []
        )
        if isinstance(binding, dict) and binding.get("blocker") == index
    ]
    if (
        entry.get("verification")
        or entry.get("verification_command")
        or bindings
        or (isinstance(request, dict) and request.get("verification"))
    ):
        raise PlanRepairRefusal("legacy-blocker-has-recorded-command")
    if request:
        raise PlanRepairRefusal("legacy-blocker-request-not-empty")
    files = _legacy_evidence(ck, ctx, evidence)
    saved = {
        key: entry.get(key)
        for key in (
            "category",
            "evidence",
            "at",
            "approval_class",
            "request",
            "purpose",
            "why",
            "version",
        )
    }
    return {
        "action": "resolve-legacy-blocker",
        "scope": {"kind": "plan", "version": ctx.version, "plan": ctx.rel},
        "record_nonce": str(record.get("nonce", "")),
        "record_sha256": _record_state_sha256(record),
        "blocker": {
            "index": index,
            "category": entry["category"],
            "fingerprint": approval_binding.blocker_fingerprint(entry),
            "saved": saved,
        },
        "evidence_files": files,
    }


def cmd_record_resolve_legacy_blocker(ck: ModuleType, args: argparse.Namespace) -> int:
    """Consume one genuine decision confirming the shown evidence; close that one blocker."""
    ctx = ck.Context(args.plan, ck.Budget(ck.BUDGET_SECONDS))
    try:
        record = _plan_repair_record(ck, ctx, args.session)
        if not ctx.plan_hash_matches(record["plan_sha256"]):
            raise PlanRecordTampered
        page = _legacy_blocker_page(ck, ctx, record, args.blocker, args.evidence)
    except PlanRepairRefusal as refusal:
        return ck._refused(refusal.reason)
    except PlanRecordTampered:
        return ck._blocked("record-tampered")
    routed = _mode_stop_plan(ck, ctx, args, record, "resolve-legacy-blocker")
    if routed is not None:
        return routed
    consumed = ck._consume(
        ctx,
        "resolve-legacy-blocker",
        page,
        args.session,
        args.text,
        record["session_id"],
    )
    if isinstance(consumed, int):
        return consumed
    pending, _session = consumed
    entry = record["blockers"][args.blocker]
    result = {
        "origin": "user-confirmed-legacy-evidence",
        "fingerprint": page["blocker"]["fingerprint"],
        "evidence": page["evidence_files"],
        "round_nonce": pending["nonce"],
        "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
        "native_predicates_changed": False,
        "technical_repair_claimed": False,
    }
    entry.update(open=False, answered=ck._now(), resolution=result)
    record["approvals"].setdefault("resolutions", []).append(
        {
            "blocker": args.blocker,
            **result,
            "page": page,
            "capture": pending.get("capture"),
            "rendered_at": pending["rendered_at"],
            "text": approval_binding.pasted(pending),
        }
    )
    approval_binding.retain_transcript_decision(record, pending)
    record["approvals_hmac"] = ck._sign(
        record,
        ck._secret(create=False) or b"",
        minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL,
        execution_protocol=ck.MINOR_EXECUTION_PROTOCOL,
    )
    ck._write_record(ctx.record_path(), record)
    print(f"RESOLVED blocker {args.blocker} (user-confirmed-legacy-evidence)")
    return 0
