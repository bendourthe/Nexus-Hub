#!/usr/bin/env python3
"""Decide whether a folder is a project that hooks may write `.nexus/` into (v4.15.28).

Usage: python _project_root.py <folder>
Exit 0: a project (write as usual). Exit 1: not a project (write nothing). Exit 2: bad usage.

Not a project: the home folder itself, and a folder inside an agent or tool settings folder
of the home folder (.claude, .codex, .cursor, ...), unless it is a git repository. A session
opened with no project has the home folder as its working folder, and the learning-capture
and session-summary hooks used to create `~/.nexus/` there.

This is the one rule for those hooks; `console-window-guard.py` keeps the same rule as
`not_a_project`, and `tests/test_project_root_rule.py` holds the two in step.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SETTINGS_FOLDERS = (".claude", ".codex", ".cursor", ".gemini", ".copilot", ".nexus-hub", ".agents", ".config")


def not_a_project(root: Path) -> bool:
    """True for the home folder and a settings folder (or a folder inside one) that is not a git repository."""
    if (root / ".git").exists():
        return False
    home = Path(os.path.expanduser("~")).resolve()
    if root == home:
        return True
    try:
        first = root.relative_to(home).parts[:1]
    except ValueError:
        return False
    return bool(first) and first[0].lower() in SETTINGS_FOLDERS


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not argv[0]:
        return 2
    try:
        root = Path(argv[0]).resolve()
    except (OSError, RuntimeError):
        return 2
    return 1 if not_a_project(root) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
