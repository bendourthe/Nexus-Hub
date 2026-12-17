#!/usr/bin/env python3
"""Compute agentic throughput metrics from local git history.

Metrics: cost per merged pull request, cycle time, and automation percent.
Local git only; the script makes no network call and reads no usage service. A
metric that cannot be computed reports ``unavailable`` with the exact reason, and
an empty window reports ``no-data``. Neither is ever reported as zero.

Pull requests are recognized by merge commits whose subject reads
``Merge pull request #N``. Squash and rebase merges leave no such commit, so a
history made only of those reports ``no-data``.

Usage:
    pulse_throughput.py --repo . --since 2026-11-01 --until 2026-12-01
        [--spend 42.50 --spend-unit USD] [--bot-pattern REGEX]
        [--attribution-forbidden]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

PR_SUBJECT = re.compile(r"^Merge pull request #(\d+)\b")
DEFAULT_BOT_PATTERN = r"dependabot|renovate|github-actions"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(repo: Path, *args: str) -> str:
    """Run git quietly, without a console window, and return stdout."""
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        stdin=subprocess.DEVNULL,
        creationflags=_NO_WINDOW,
    )
    return done.stdout


def merged_pull_requests(repo: Path, since: str, until: str) -> list[dict[str, Any]]:
    """Return merge-commit PRs in the window, each with a first-commit time."""
    fmt = "%H\x1f%P\x1f%cI\x1f%s"
    out = git(
        repo,
        "log",
        "--merges",
        "--first-parent",
        f"--since={since}",
        f"--until={until}",
        f"--format={fmt}",
    )
    prs: list[dict[str, Any]] = []
    for line in out.splitlines():
        _sha, parents, merged_at, subject = line.split("\x1f", 3)
        match = PR_SUBJECT.match(subject)
        pair = parents.split()
        if match is None or len(pair) != 2:
            continue
        first = git(
            repo, "log", "--reverse", "--format=%aI", f"{pair[0]}..{pair[1]}"
        ).splitlines()
        prs.append(
            {
                "number": int(match.group(1)),
                "subject": subject,
                "merged_at": merged_at,
                "opened_proxy": first[0] if first else None,
            }
        )
    return prs


def _hours(start: str, end: str) -> float:
    return (
        datetime.fromisoformat(end) - datetime.fromisoformat(start)
    ).total_seconds() / 3600


def cycle_time(prs: list[dict[str, Any]]) -> dict[str, Any]:
    hours = [
        _hours(p["opened_proxy"], p["merged_at"]) for p in prs if p["opened_proxy"]
    ]
    if not hours:
        return {
            "status": "no-data",
            "reason": "no merged pull request has a readable first commit",
        }
    return {
        "status": "ok",
        "unit": "hours",
        "median": round(statistics.median(hours), 1),
        "count": len(hours),
        "definition": "first branch commit author time to merge commit time; a proxy, since the pull request open time is not in git",
    }


def cost_per_pr(
    prs: list[dict[str, Any]], spend: float | None, unit: str | None
) -> dict[str, Any]:
    if spend is None or not unit:
        return {
            "status": "unavailable",
            "reason": "no local spend figure and unit supplied; the shared usage probe reports window percent, not spend",
        }
    return {
        "status": "ok",
        "unit": f"{unit} per merged pull request",
        "value": round(spend / len(prs), 2),
    }


def automation(
    prs: list[dict[str, Any]], pattern: str, forbidden: bool
) -> dict[str, Any]:
    visible = sum(1 for p in prs if re.search(pattern, p["subject"], re.IGNORECASE))
    identity = {"identity_visible_prs": visible, "total_prs": len(prs)}
    if forbidden:
        return {
            "status": "unavailable",
            "reason": "this repository forbids AI attribution, so agent and human authorship cannot be separated from git",
            **identity,
        }
    return {
        "status": "ok",
        "unit": "percent",
        "value": round(100 * visible / len(prs), 1),
        "limit": "counts only work under a bot identity or branch name; agent work committed under a human identity is not seen",
        **identity,
    }


def compute(
    repo: Path, since: str, until: str, args: argparse.Namespace
) -> dict[str, Any]:
    window = {"since": since, "until": until}
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        reason = "shallow clone: history is truncated, so every metric is unavailable"
        return {
            "window": window,
            **{
                k: {"status": "unavailable", "reason": reason}
                for k in ("cost_per_pr", "cycle_time", "automation_percent")
            },
        }
    prs = merged_pull_requests(repo, since, until)
    if not prs:
        empty = {
            "status": "no-data",
            "reason": "no merge-commit pull request in the window",
        }
        return {
            "window": window,
            "merged_prs": 0,
            "cost_per_pr": empty,
            "cycle_time": empty,
            "automation_percent": empty,
        }
    return {
        "window": window,
        "merged_prs": len(prs),
        "cost_per_pr": cost_per_pr(prs, args.spend, args.spend_unit),
        "cycle_time": cycle_time(prs),
        "automation_percent": automation(
            prs, args.bot_pattern, args.attribution_forbidden
        ),
    }


def _spend(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {value!r}") from None
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be a finite number, zero or more")
    return number


def _pattern(value: str) -> str:
    try:
        re.compile(value)
    except re.error as exc:
        raise argparse.ArgumentTypeError(f"invalid regex: {exc}") from None
    return value


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--spend", type=_spend)
    ap.add_argument("--spend-unit")
    ap.add_argument("--bot-pattern", type=_pattern, default=DEFAULT_BOT_PATTERN)
    ap.add_argument("--attribution-forbidden", action="store_true")
    args = ap.parse_args(argv)
    try:
        result = compute(Path(args.repo), args.since, args.until, args)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        lines = str(getattr(exc, "stderr", "") or exc).strip().splitlines()
        print(f"error: git failed: {lines[-1] if lines else exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
