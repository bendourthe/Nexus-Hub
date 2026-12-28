#!/usr/bin/env python3
"""Count the incidents a gate prevented, from local Git history only.

    python prevented-incidents.py --repo . [--branch HEAD] [--days 90]

A qualifying event is one (gate, flag id) pair recorded as

    Gate-Cleared: <gate> <flag-id>

on the commit that addressed the flag, either as a line in its message or in a
note under `refs/notes/gates`. Write it only after the gate was re-run and passed.
The event counts when that commit is not a merge, is reachable from the branch
(the work merged), and is inside the window. The window ends at the branch tip's
commit time, not at the current clock, so two people counting the same history
get the same number.

Verdicts: `MEASURED` with a count (possibly 0), or `UNMEASURED` when the history
holds no record at all or is shallow, because zero records is not evidence that
nothing was prevented. Standard library only; runs local Git commands and makes
no network call.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

NOTES_REF = "refs/notes/gates"
RECORD = re.compile(r"^Gate-Cleared:(.*)$", re.M)


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        check=False,
        timeout=300,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}"
        )
    return done.stdout.decode("utf-8", "replace")


def _iso(timestamp: int) -> str:
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).isoformat()


def measure(repo: Path, branch: str = "HEAD", days: int = 90) -> dict:
    tip = _git(
        repo, "rev-parse", "--verify", "--end-of-options", f"{branch}^{{commit}}"
    ).strip()
    until = int(_git(repo, "show", "-s", "--format=%ct", tip).strip())
    since = until - days * 86400
    result: dict = {
        "branch": branch,
        "tip": tip,
        "window": {"since": _iso(since), "until": _iso(until), "days": days},
        "count": 0,
        "status": "UNMEASURED",
        "events": [],
        "excluded": {
            "unmerged": 0,
            "merge_commit": 0,
            "outside_window": 0,
            "unattributed": 0,
            "duplicate": 0,
        },
    }
    if _git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        result["reason"] = "shallow clone: history is incomplete"
        return result

    merged = set(_git(repo, "rev-list", tip).split())
    log = _git(
        repo,
        "log",
        "--all",
        "--date-order",
        "--reverse",
        f"--notes={NOTES_REF}",
        "--format=%H%x00%P%x00%ct%x00%B%x00%N%x01",
    )
    excluded = result["excluded"]
    seen: set[tuple[str, str]] = set()
    records = 0
    for entry in log.split("\x01"):
        parts = entry.lstrip("\n").split("\0")
        # The notes commits themselves appear under --all and are not work.
        if len(parts) != 5:
            continue
        sha, parents, stamp, message, note = parts
        for match in RECORD.finditer(f"{message}\n{note}".replace("\r", "")):
            fields = match.group(1).split()
            if len(fields) != 2:
                excluded["unattributed"] += 1
                continue
            records += 1
            gate, flag = fields
            if sha not in merged:
                excluded["unmerged"] += 1
            elif len(parents.split()) > 1:
                excluded["merge_commit"] += 1
            elif not since <= int(stamp) <= until:
                excluded["outside_window"] += 1
            elif (gate, flag) in seen:
                excluded["duplicate"] += 1
            else:
                seen.add((gate, flag))
                result["events"].append(
                    {
                        "gate": gate,
                        "flag": flag,
                        "fix_commit": sha,
                        "committed": _iso(int(stamp)),
                    }
                )
    result["count"] = len(result["events"])
    if records:
        result["status"] = "MEASURED"
    else:
        result["reason"] = (
            "no Gate-Cleared record exists in this history, so 0 is not evidence that nothing was prevented"
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--branch", default="HEAD")
    parser.add_argument("--days", type=int, default=90)
    args = parser.parse_args(argv)
    try:
        result = measure(Path(args.repo).resolve(), args.branch, args.days)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "UNMEASURED", "reason": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
