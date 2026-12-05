"""Admission boundary for direct, standard-tier Opus 4.6 Messages requests.

One million context tokens at the most expensive permitted input rate plus the
requested output maximum bounds a call before transport. Unknown responses keep
the full reservation. No model alias, server tool, paid add-on or beta is allowed.
Rates: https://platform.claude.com/docs/en/about-claude/pricing
Context: https://platform.claude.com/docs/en/about-claude/models/overview
"""
from __future__ import annotations

from pathlib import Path

from .t027_budget import Refused, admit_spawns, reserve, settle

MODEL = "claude-opus-4-6"
CONTEXT = 1_048_576
OUTPUT_LIMIT = 16_384
# Billionths of USD per token. Treat even a cache hit as a five-minute write.
INPUT_RATE = 6_250
OUTPUT_RATE = 25_000
CLIENT_TOOLS = {"Agent"}
FIELDS = {"model", "max_tokens", "messages", "system", "tools", "tool_choice",
          "temperature", "thinking", "output_config", "metadata", "stream",
          "service_tier", "cache_control"}
USAGE_FIELDS = {"input_tokens", "output_tokens", "cache_creation_input_tokens",
                "cache_read_input_tokens", "cache_creation", "service_tier",
                "inference_geo", "server_tool_use"}


def validate_cache(value):
    if isinstance(value, dict):
        if "cache_control" in value and value["cache_control"] not in (
                {"type": "ephemeral"}, {"type": "ephemeral", "ttl": "5m"}):
            raise Refused("Unsupported cache rate")
        for child in value.values():
            validate_cache(child)
    elif isinstance(value, list):
        for child in value:
            validate_cache(child)


def prepare(request: dict) -> dict:
    if request.get("context_management") == {"edits": [{"type": "clear_thinking_20251015", "keep": "all"}]}:
        request = {k: v for k, v in request.items() if k != "context_management"}
    if set(request) - FIELDS or request.get("model") != MODEL:
        raise Refused("Unqualified model or request option")
    limit = request.get("max_tokens")
    if type(limit) is not int or limit <= 0 or request.get("service_tier", "standard_only") != "standard_only":
        raise Refused("Unsupported output limit or billing tier")
    for tool in request.get("tools", []):
        if (not isinstance(tool, dict) or tool.get("name") not in {"Read", "Agent"}
                or set(tool) - {"name", "description", "input_schema", "cache_control"}):
            raise Refused("Only the reviewer tool is qualified")
    if set(request.get("output_config", {})) - {"effort"}:
        raise Refused("Unsupported output configuration")
    allowed_blocks = {"text", "tool_use", "tool_result", "thinking", "redacted_thinking"}
    def check_content(content):
        if isinstance(content, str):
            return
        if not isinstance(content, list):
            raise Refused("Unsupported message content")
        for block in content:
            if not isinstance(block, dict) or block.get("type") not in allowed_blocks:
                raise Refused("Unsupported message content")
            if block["type"] == "tool_result":
                check_content(block.get("content", ""))
    for message in request["messages"]:
        check_content(message["content"])
    check_content(request.get("system", ""))
    validate_cache(request)
    # The CLI requires at least one recognized tool to initialize each historical
    # reviewer. The full diff is inline, so never expose Read to the model.
    tools = [t for t in request.get("tools", []) if t["name"] in CLIENT_TOOLS]
    return dict(request, tools=tools, max_tokens=min(limit, OUTPUT_LIMIT), service_tier="standard_only",
                inference_geo="global", stream=False)


def tokens(usage: dict, name: str) -> int:
    value = usage.get(name)
    if type(value) is not int or value < 0:
        raise Refused("Missing or invalid usage field: " + name)
    return value


def dispatch(path: Path, arm: str, request: dict, send) -> dict:
    """send performs exactly one standard Messages request and never retries."""
    outbound = prepare(request)
    maximum = CONTEXT * INPUT_RATE + outbound["max_tokens"] * OUTPUT_RATE
    call = reserve(path, arm, maximum)
    result = send(outbound)
    if result.get("model") != MODEL or result.get("type") != "message":
        raise Refused("Unverified provider response")
    usage = result["usage"]
    cache = usage.get("cache_creation") or {}
    if (not isinstance(cache, dict) or set(cache) - {"ephemeral_1h_input_tokens", "ephemeral_5m_input_tokens"}
            or cache.get("ephemeral_1h_input_tokens", 0) != 0):
        raise Refused("Unsupported cache billing dimensions")
    if (set(usage) - USAGE_FIELDS or usage.get("service_tier") != "standard"
            or usage.get("server_tool_use") or usage.get("inference_geo") not in (None, "global")):
        raise Refused("Unqualified billing dimensions")
    inputs = sum(tokens(usage, key) for key in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    outputs = tokens(usage, "output_tokens")
    if inputs > CONTEXT or outputs > outbound["max_tokens"]:
        raise Refused("Usage exceeds qualified model limits")
    reviewers = []
    advertised = {tool["name"] for tool in outbound["tools"]}
    for block in result["content"]:
        if block["type"] in ("text", "thinking", "redacted_thinking"):
            continue
        if block["type"] != "tool_use" or block.get("name") not in advertised:
            raise Refused("Unsupported response tool")
        if block["name"] == "Agent":
            args = block["input"]
            if (not isinstance(args, dict) or set(args) != {"subagent_type", "description", "prompt"}
                    or any(not isinstance(v, str) or not v.strip() for v in args.values())):
                raise Refused("Unsupported reviewer invocation")
            reviewers.append(args["subagent_type"])
    settle(path, call, inputs * INPUT_RATE + outputs * OUTPUT_RATE)
    admit_spawns(path, arm, reviewers)
    return result
