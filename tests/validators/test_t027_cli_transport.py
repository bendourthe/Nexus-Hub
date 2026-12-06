"""Run the local Claude CLI against a synthetic Messages endpoint without provider credentials."""
import json
import os
import secrets
import shutil
import subprocess
import threading

import pytest

from scripts.dev.t027_budget import initialize
from scripts.dev.t027_arms import run_arm
from scripts.dev.t027_transport import server


def test_actual_cli_reads_synthetic_stream(tmp_path):
    exe = shutil.which("claude")
    if not exe:
        pytest.skip("local Claude Code installation required")
    db = tmp_path / "ledger.sqlite"
    initialize(db)
    received = []
    def synthetic(body):
        assert body["inference_geo"] == "global"
        assert body["service_tier"] == "standard_only"
        received.append(body["model"])
        return {"id": "msg_fixture", "type": "message", "role": "assistant",
                "model": body["model"], "content": [{"type": "text", "text": "fixture-ok"}],
                "stop_reason": "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 3, "output_tokens": 2, "cache_read_input_tokens": 0,
                          "cache_creation_input_tokens": 0, "service_tier": "standard"}}
    key = secrets.token_hex(32)
    with server(db, "A", key, synthetic) as srv:
        listener = threading.Thread(target=srv.serve_forever, daemon=True)
        listener.start()
        profile = tmp_path / "profile"
        profile.mkdir()
        work = tmp_path / "work"
        work.mkdir()
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "PATHEXT", "COMSPEC",
               "TEMP", "TMP", "LANG") if k in os.environ}
        env.update(HOME=str(profile), USERPROFILE=str(profile), APPDATA=str(profile),
                   LOCALAPPDATA=str(profile), CLAUDE_CONFIG_DIR=str(profile),
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
                   ANTHROPIC_BASE_URL=f"http://127.0.0.1:{srv.server_port}",
                   ANTHROPIC_API_KEY=key, API_MAX_RETRIES="0")
        try:
            result = subprocess.run([exe, "-p", "--model", "claude-opus-4-6", "--effort", "max",
                    "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                    "--output-format", "json", "Answer briefly."], cwd=work, env=env,
                    capture_output=True, encoding="utf-8", errors="replace", timeout=75,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            srv.shutdown()
            listener.join()
    assert result.returncode == 0, result.stderr + result.stdout
    assert received
    assert json.loads(result.stdout)["result"] == "fixture-ok"


def test_historical_arms_run_three_distinct_reviewers_with_expected_effort(tmp_path):
    if not shutil.which("claude"):
        pytest.skip("local Claude Code installation required")
    db = tmp_path / "budget.sqlite"
    initialize(db)
    for arm, expected in (("A", "max"), ("B", "high")):
        reviewers = iter(("code-reviewer", "maintainability-reviewer", "testing-reviewer"))
        child_efforts = []
        def synthetic(request):
            parent = any(t["name"] == "Agent" for t in request["tools"])
            reviewer = next(reviewers, None) if parent else None
            if not parent:
                child_efforts.append(request["output_config"]["effort"])
            block = {"type": "text", "text": "fixture-ok"}
            if reviewer:
                block = {"type": "tool_use", "name": "Agent", "id": "tool_" + reviewer,
                         "input": {"subagent_type": reviewer, "description": "Review fixture",
                                   "prompt": "Review the inline change from sum(prices) to sum(set(prices))."}}
            return {"id": "msg_fixture", "type": "message", "role": "assistant", "model": request["model"],
                    "content": [block], "stop_reason": "tool_use" if reviewer else "end_turn",
                    "stop_sequence": None, "usage": {"input_tokens": 3, "output_tokens": 2,
                    "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "service_tier": "standard"}}
        report = run_arm(arm, tmp_path / arm, db, synthetic)
        assert report["subagent_stats"]["completed"] == 3
        assert child_efforts == [expected] * 3
        assert len(list((tmp_path / arm).rglob("agent-*.jsonl"))) == 3
