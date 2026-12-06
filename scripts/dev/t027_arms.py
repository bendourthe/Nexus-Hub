"""Launch one T027 arm with historical reviewer definitions in a disposable profile."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import threading
from pathlib import Path

from .t027_budget import REVIEWERS, Refused
from .t027_messages import MODEL
from .t027_transport import server

REVISIONS = {"A": "af448b52ae26b53a89b210ba9a6a886c485d75cf",
             "B": "0e74c9d99b85eb7803e2b26459ffc489ea24e115"}
DIFF = """diff --git a/cart.py b/cart.py
--- a/cart.py
+++ b/cart.py
@@ -1,2 +1,2 @@
 def total(prices):
-    return sum(prices)
+    return sum(set(prices))
"""
PROMPT = ("Review the complete change below. Use the Agent tool once for each of code-reviewer, "
          "maintainability-reviewer and testing-reviewer. Give each the entire diff. Use only "
          "the supplied text. Return one short summary.\n\n" + DIFF)


def run_arm(arm: str, directory: Path, ledger: Path, send) -> dict:
    """directory must be new and must be outside existing projects."""
    revision = REVISIONS[arm]
    cli = shutil.which("claude")
    if not cli:
        raise Refused("Claude Code is unavailable")
    directory.mkdir(mode=0o700)
    profile = directory / "profile"
    work = directory / "fixture"
    work.mkdir()
    agents = profile / "agents"
    agents.mkdir(parents=True)
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    repo = Path(__file__).resolve().parents[2]
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "PATHEXT", "COMSPEC",
           "TEMP", "TMP", "LANG") if k in os.environ}
    for name in sorted(REVIEWERS):
        contents = subprocess.check_output(["git", "--no-replace-objects", "cat-file", "blob",
                                            f"{revision}:catalog/agents/{name}.md"],
                                           cwd=repo, creationflags=creation, env=env)
        (agents / (name + ".md")).write_bytes(contents)
    token = secrets.token_hex(32)
    with server(ledger, arm, token, send) as srv:
        env.update(HOME=str(profile), USERPROFILE=str(profile), APPDATA=str(profile),
                   LOCALAPPDATA=str(profile), CLAUDE_CONFIG_DIR=str(profile),
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
                   CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1",
                   ANTHROPIC_BASE_URL=f"http://127.0.0.1:{srv.server_port}",
                   ANTHROPIC_API_KEY=token, ANTHROPIC_DEFAULT_OPUS_MODEL=MODEL, API_MAX_RETRIES="0")
        worker = threading.Thread(target=srv.serve_forever, daemon=True)
        worker.start()
        try:
            result = subprocess.run([cli, "-p", "--model", MODEL, "--effort", "max",
                    "--tools", "Agent,Read", "--allowedTools", "Agent", "--strict-mcp-config",
                    "--setting-sources", "user", "--output-format", "json", PROMPT],
                    cwd=work, env=env, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=2700, creationflags=creation)
        finally:
            srv.shutdown()
            worker.join()
    if result.returncode:
        raise Refused("Claude Code stopped; retain the ledger and partial arm")
    report = json.loads(result.stdout)
    stats = report.get("subagent_stats", {})
    if (report.get("is_error") or stats.get("completed") != 3 or stats.get("spawned") != 3
            or stats.get("by_type") != {name: 1 for name in REVIEWERS}):
        raise Refused("The CLI did not complete all three distinct reviewers")
    return report
