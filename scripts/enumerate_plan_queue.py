#!/usr/bin/env python3
"""Enumerate the repository's plan queue deterministically.

Maintainer tooling for the plan-queue continuity workflow. Walks every plan
under the release documentation tree and reports, per plan, the inputs a
staleness or ordering decision needs: version, slug, status, open and completed
task counts, and the repository paths its task lines name.

Two failure modes this exists to prevent, both previously observed:

- A directory listing is alphabetical, which orders ``v3.10`` before ``v3.5``.
  Versions are parsed into integers and sorted on those.
- Plans routinely live several minors ahead of the in-flight version, so a scan
  scoped to the current minor cannot see them. The whole tree is scanned.

One finding this exists to surface: an open task count does NOT identify the
queue. Shipped and abandoned plans retain unchecked task lines, several of them
larger than any genuinely queued plan. The declared status is reported
alongside the counts so a caller never treats "has open tasks" as membership.

Status vocabulary and contradictions. A declared status is a self-asserted
string nothing keeps in sync, so it is checked two ways. Its leading word is
validated against the closed vocabulary ``STATUS_VOCABULARY``; an unrecognized
value is reported verbatim with a warning and never coerced. Separately, a
declared status that disagrees with observed task counts is reported as a
CONTRADICTION with both sides shown. A CONTRADICTION is evidence for a human,
never a ranking input and never a membership fallback: the plan-queue-assessment
skill keeps sole authority over membership. Sunset: the undeclared-status branch
exists for archived plans only and is retired when no unshipped plan lacks a
declared status.

Exit codes: 0 clean scan, 1 at least one plan could not be parsed (it is still
listed, with the reason), 2 usage or environment error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path

# A strict task line. The trailing space matters: without it, an exit-checklist
# item beginning "The ..." matches "T" and inflates every count.
TASK_LINE = re.compile(r"^- \[(?P<mark>[ xX])\] (?P<id>T\d{3}) ")

# Repository paths named inside a task line. Two conventions are in use across
# the tree and BOTH must be read: backtick-quoted (`docs/releases/.../x.md`) and
# bare trailing paths. Matching only the quoted form returned zero touched paths
# for three of five live plans, which would report a false "no impact" for every
# pair involving them.
TOUCHED_PATH = re.compile(
    r"`([A-Za-z0-9_][A-Za-z0-9_./-]*(?:\.[A-Za-z0-9]{1,6}|/))`"
    r"|(?<![`\w/])([A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_.-]+)+(?:\.[A-Za-z0-9]{1,6}|/))"
)

STATUS_LINE = re.compile(r"^\*\*Status\*\*:\s*(?P<status>.+?)\s*$", re.MULTILINE)
VERSION_DIR = re.compile(r"^v(?P<major>\d+)\.(?P<minor>\d+)$")
PLAN_VERSION = re.compile(
    r"^v(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)-(?P<slug>.+)$"
)

UNKNOWN_STATUS = "unknown (no parseable Status line)"

# The closed set a plan's leading status word must belong to. It is the same
# one-token vocabulary the implementation-plan skill's plan contract and
# plan_status.py already enforce for new plans; the enumerator checks the leading
# word so a legacy free-text status is reported rather than rejected.
STATUS_VOCABULARY = (
    "queued",
    "in-progress",
    "complete",
    "superseded",
    "shipped",
    "blocked",
)
_LEADING_WORD = re.compile(r"[A-Za-z][A-Za-z-]*")
_FINISHED = ("complete", "shipped")
_NOT_STARTED = ("queued",)
_NOT_DONE = ("queued", "in-progress")


def declared_status(status: str) -> str | None:
    """Return the vocabulary word a status line starts with, or None.

    Only a leading word that is exactly a vocabulary member counts. Nothing is
    coerced: ``in progress`` (two words) and ``Authored ...`` return None.
    """
    match = _LEADING_WORD.match(status.strip().strip("`*_ "))
    if match is None:
        return None
    word = match.group(0).lower()
    return word if word in STATUS_VOCABULARY else None


def contradiction(declared: str | None, open_tasks: int, done_tasks: int) -> str | None:
    """Describe a disagreement between a declared status and task counts."""
    if declared in _FINISHED and open_tasks > 0:
        return f"declared {declared} but {open_tasks} task line(s) are still open"
    if declared in _NOT_DONE and open_tasks == 0 and done_tasks > 0:
        return f"declared {declared} but all {done_tasks} task line(s) are checked"
    if declared in _NOT_STARTED and done_tasks > 0 and open_tasks > 0:
        return f"declared {declared} but {done_tasks} task line(s) are already checked"
    return None


@dataclass
class Plan:
    """One plan file and the decision inputs read from it."""

    path: str
    major: int
    minor: int
    patch: int | None
    slug: str
    status: str
    open_tasks: int
    done_tasks: int
    touched: list[str] = field(default_factory=list)
    error: str | None = None
    note: str | None = None
    warning: str | None = None
    contradiction: str | None = None

    @property
    def version(self) -> str:
        if self.patch is None:
            return f"v{self.major}.{self.minor}"
        return f"v{self.major}.{self.minor}.{self.patch}"

    @property
    def sort_key(self) -> tuple[int, int, int, str]:
        # Sort on parsed integers, never lexically. A patchless legacy plan
        # sorts before v<major>.<minor>.0 rather than being dropped.
        return (
            self.major,
            self.minor,
            -1 if self.patch is None else self.patch,
            self.slug,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "version": self.version,
            "slug": self.slug,
            "path": self.path,
            "status": self.status,
            "open_tasks": self.open_tasks,
            "done_tasks": self.done_tasks,
            "touched": self.touched,
            "error": self.error,
            "note": self.note,
            "warning": self.warning,
            "contradiction": self.contradiction,
        }


def _parse_version_dir(name: str) -> tuple[int, int] | None:
    match = VERSION_DIR.match(name)
    if match is None:
        return None
    return int(match.group("major")), int(match.group("minor"))


def _parse_plan_name(stem: str, fallback: tuple[int, int]) -> tuple[int | None, str]:
    """Return (patch, slug) for a plan filename, tolerating legacy names."""
    match = PLAN_VERSION.match(stem)
    if match is None:
        # Legacy plans predate the versioned filename convention. They are real
        # plans and must stay in the queue, so they take the directory version
        # with no patch rather than being reported as a parse failure.
        return None, stem
    if (int(match.group("major")), int(match.group("minor"))) != fallback:
        # A filename disagreeing with its directory is a real inconsistency, but
        # the directory is authoritative for placement.
        pass
    return int(match.group("patch")), match.group("slug")


def _read_plan(path: Path, root: Path, version: tuple[int, int]) -> Plan:
    rel = path.relative_to(root).as_posix()
    major, minor = version
    patch, slug = _parse_plan_name(path.stem, version)

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        # Reported, never omitted: an unreadable plan is invisible in every
        # downstream ranking if it is silently dropped.
        return Plan(
            path=rel,
            major=major,
            minor=minor,
            patch=patch,
            slug=slug,
            status=UNKNOWN_STATUS,
            open_tasks=0,
            done_tasks=0,
            error=f"unreadable: {exc.__class__.__name__}",
        )

    open_tasks = 0
    done_tasks = 0
    touched: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        match = TASK_LINE.match(line)
        if match is None:
            continue
        if match.group("mark") == " ":
            open_tasks += 1
        else:
            done_tasks += 1
        for quoted, bare in TOUCHED_PATH.findall(line):
            candidate = quoted or bare
            if candidate and candidate not in seen:
                seen.add(candidate)
                touched.append(candidate)

    status_match = STATUS_LINE.search(text)
    status = status_match.group("status") if status_match else UNKNOWN_STATUS
    # A missing Status line is common on older plans and is NOT a parse failure.
    # Treating it as one would make every run exit 1 and the exit code useless.
    # It is reported as a note so a caller knows membership is undeclared.
    note = None if status_match else "no Status line; membership is undeclared"
    declared = declared_status(status) if status_match else None
    warning = None
    if status_match and declared is None:
        warning = f"unrecognized status value {status!r}; expected one of {', '.join(STATUS_VOCABULARY)}"

    return Plan(
        path=rel,
        major=major,
        minor=minor,
        patch=patch,
        slug=slug,
        status=status,
        open_tasks=open_tasks,
        done_tasks=done_tasks,
        touched=touched,
        note=note,
        warning=warning,
        contradiction=contradiction(declared, open_tasks, done_tasks),
    )


def enumerate_plans(root: Path) -> list[Plan]:
    """Scan the whole release tree and return plans in numeric version order."""
    releases = root / "docs" / "releases"
    if not releases.is_dir():
        return []

    plans: list[Plan] = []
    for major_dir in sorted(releases.iterdir()):
        if not major_dir.is_dir():
            continue
        for minor_dir in sorted(major_dir.iterdir()):
            if not minor_dir.is_dir():
                continue
            version = _parse_version_dir(minor_dir.name)
            if version is None:
                continue
            plans_dir = minor_dir / "plans"
            if not plans_dir.is_dir():
                continue
            for plan_path in sorted(plans_dir.glob("*.md")):
                plans.append(_read_plan(plan_path, root, version))

    plans.sort(key=lambda p: p.sort_key)
    return plans


def render_table(plans: Sequence[Plan]) -> str:
    if not plans:
        return "No plans found."
    width = max(len(p.version) for p in plans)
    lines = [f"{'VERSION'.ljust(width)}  OPEN  DONE  SLUG"]
    for plan in plans:
        flag = "  ERROR" if plan.error else ("  ?" if plan.note else "")
        if plan.contradiction:
            flag += "  CONTRADICTION"
        elif plan.warning:
            flag += "  !"
        lines.append(
            f"{plan.version.ljust(width)}  {plan.open_tasks:>4}  {plan.done_tasks:>4}  {plan.slug}{flag}"
        )
    errored = [p for p in plans if p.error]
    if errored:
        lines.append("")
        lines.append("Errors (reported, never omitted):")
        for plan in errored:
            lines.append(f"  {plan.version} {plan.slug}: {plan.error}")
    for plan in plans:
        if plan.contradiction:
            lines.append("")
            lines.append(f"CONTRADICTION {plan.version} {plan.slug}: {plan.contradiction}")
    warned = [p for p in plans if p.warning]
    if warned:
        lines.append("")
        lines.append(
            f"Unrecognized status vocabulary: {len(warned)} plan(s); values are reported verbatim, never coerced."
        )
    undeclared = [p for p in plans if p.note and not p.error]
    if undeclared:
        lines.append("")
        lines.append(
            f"Undeclared status: {len(undeclared)} plan(s) carry no Status line."
        )
    lines.append("")
    lines.append(
        "An open task count is NOT queue membership: shipped and abandoned plans "
        "retain unchecked task lines. Read the status before ranking."
    )
    return "\n".join(lines)


# A version reference that a renumber must repair. Only `v`-prefixed forms are
# matched: a bare section number such as the heading "#### 4.10 - Publication"
# is NOT a version, and rewriting it corrupts the document. That trap has
# actually occurred.
def _version_reference(version: str) -> re.Pattern:
    return re.compile(r"(?<![\w.])" + re.escape(version) + r"(?!\d)")


# A line that deliberately records history keeps its original claim, so it is
# exempt when it also carries a dated renumber note. Repair a historical claim
# with a note, never a silent restatement.
HISTORICAL_NOTE = re.compile(
    r"renumbered|renamed|was swapped|at authoring time|formerly", re.I
)


def find_residual_references(
    root: Path, old_version: str, *, skip: Sequence[str] = ()
) -> list[tuple[str, int, str]]:
    """Return every surviving reference to `old_version` after a renumber.

    A single survivor is a failure: the renumber left a broken link or a stale
    tracker row. Scan Markdown throughout the tree and JSON under docs/, not
    generated inventories under data/. Lines carrying a dated renumber note
    are exempt, because a historical claim is repaired with a note rather
    than a restatement.
    """
    pattern = _version_reference(old_version)
    skipped = tuple(skip)
    findings: list[tuple[str, int, str]] = []

    for path in sorted(chain(root.rglob("*.md"), (root / "docs").rglob("*.json"))):
        parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in parts):
            continue
        rel = path.relative_to(root).as_posix()
        if any(rel.startswith(s) for s in skipped):
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(lines, start=1):
            if pattern.search(line) and not HISTORICAL_NOTE.search(line):
                findings.append((rel, number, line.strip()))

    return findings


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    parser.add_argument(
        "--json", action="store_true", help="emit JSON instead of a table"
    )
    parser.add_argument(
        "--check-residual",
        metavar="OLD_VERSION",
        help="after a renumber, fail if any reference to OLD_VERSION survives",
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="PREFIX",
        help=(
            "path prefix to exclude from --check-residual, repeatable. Use ONLY for a "
            "closed version's sealed record, where a reference describes the queue as it "
            "stood and rewriting it would falsify evidence. Every skip is printed."
        ),
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"error: root is not a directory: {root}", file=sys.stderr)
        return 2

    if args.check_residual:
        findings = find_residual_references(root, args.check_residual, skip=args.skip)
        for prefix in args.skip:
            print(f"skipping {prefix} (excluded from the residual scan)")
        if findings:
            print(
                f"residual references to {args.check_residual} ({len(findings)}):",
                file=sys.stderr,
            )
            for rel, number, line in findings:
                print(f"  {rel}:{number}: {line[:120]}", file=sys.stderr)
            return 1
        print(f"no residual references to {args.check_residual}")
        return 0

    plans = enumerate_plans(root)

    if args.json:
        print(json.dumps({"plans": [p.as_dict() for p in plans]}, indent=2))
    else:
        print(render_table(plans))

    return 1 if any(p.error for p in plans) else 0


if __name__ == "__main__":
    sys.exit(main())
