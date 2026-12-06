"""Admission boundary for direct, standard-tier Opus 4.6 Messages requests.

One million context tokens at the most expensive permitted input rate plus the
requested output maximum bounds a call before transport. Unknown responses keep
the full reservation. No model alias, server tool, paid add-on or beta is allowed.
Rates: https://platform.claude.com/docs/en/about-claude/pricing
Context: https://platform.claude.com/docs/en/about-claude/models/overview
"""
from __future__ import annotations

from pathlib import Path

from .t027_budget import Refused, admit_spawns, reserve, settle, stop

MODEL = "claude-opus-4-6"
CONTEXT = 1_048_576
OUTPUT_LIMIT = 16_384
# Billionths of USD per token. Treat even a cache hit as a five-minute write.
INPUT_RATE = 6_250
OUTPUT_RATE = 25_000
# The provider counts each request before it is reserved. The count is documented as an
# estimate, so the reservation adds 10 percent plus 1,024 tokens and never exceeds the
# full-context worst case. A cost above it is still recorded and stops the experiment.
# https://platform.claude.com/docs/en/build-with-claude/token-counting
COUNT_FIELDS = {"model", "messages", "system", "tools", "tool_choice", "thinking", "output_config",
                "cache_control"}
COUNT_PAD = 1_024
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


def reservation(counted: int | None, max_tokens: int) -> int:
    """Reserve a counted request with a margin; an uncounted request reserves the worst case."""
    if counted is None:
        tokens = CONTEXT
    elif type(counted) is not int or not 0 <= counted <= CONTEXT:
        raise Refused("Invalid token count")
    else:
        tokens = min(CONTEXT, -(-counted * 11 // 10) + COUNT_PAD)
    return tokens * INPUT_RATE + max_tokens * OUTPUT_RATE


def dispatch(path: Path, arm: str, request: dict, send) -> dict:
    """send performs exactly one standard Messages request and never retries."""
    outbound = prepare(request)
    counted = send.count_input(path, outbound) if hasattr(send, "count_input") else None
    maximum = reservation(counted, outbound["max_tokens"])
    call = reserve(path, arm, maximum)
    result = None
    try:
        if hasattr(send, "send_reserved"):
            result = send.send_reserved(path, arm, call, outbound, maximum)
        else:
            result = send(outbound)
        reviewers, cost = _verified(result, outbound)
        settle(path, call, cost)
        admit_spawns(path, arm, reviewers)
    except Exception:
        # Once a call is reserved, a counted reservation is no longer a safe bound for an
        # unknown outcome: record what can be read and stop the whole experiment.
        _stop_after_failure(path, call, maximum, result)
        raise
    if hasattr(send, "release"):
        send.release()
    return result


def _usage_cost(result) -> int | None:
    """The cost a reply's usage states, or None when it cannot be read as plain token counts."""
    usage = result.get("usage") if isinstance(result, dict) else None
    if not isinstance(usage, dict):
        return None
    counts = [usage.get(key, 0) for key in ("input_tokens", "cache_creation_input_tokens",
                                             "cache_read_input_tokens", "output_tokens")]
    if any(type(value) is not int or value < 0 for value in counts):
        return None
    return sum(counts[:3]) * INPUT_RATE + counts[3] * OUTPUT_RATE


def _stop_after_failure(path: Path, call: int, reserved: int, result) -> None:
    try:
        cost = _usage_cost(result)
        if cost is not None and cost > reserved:
            settle(path, call, cost)
    except Exception:
        pass  # An overrun settle refuses by design; a storage fault must not skip the stop below.
    finally:
        stop(path, call)


def _verified(result: dict, outbound: dict) -> tuple[list[str], int]:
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
    return reviewers, inputs * INPUT_RATE + outputs * OUTPUT_RATE
