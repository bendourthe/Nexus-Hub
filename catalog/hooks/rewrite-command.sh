#!/usr/bin/env bash
# rewrite-command.sh -- PreToolUse delegate for the shared rewrite decision.
# Asks python -m nexus_context_compressor rewrite and maps 0/1/2/3 onto a
# PreToolUse permissionDecision. Fail-open to passthrough (never auto-allow).

set -euo pipefail
# Python children (stdin parsing, plan_status.py, the compressor) must read and
# write UTF-8 on every host; Windows Git Bash otherwise uses the ANSI code page.
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8

if ! command -v python3 >/dev/null 2>&1 && ! command -v python >/dev/null 2>&1; then
  exit 0
fi
PYBIN="$(command -v python3 || command -v python)"

# The advisory is the only text this hook prints. It reaches the agent as
# PreToolUse additionalContext, so it starts with the tag like every other hook
# message. Decision record:
# docs/decisions/implemented/tooling/2026-10-30-hook-messages-name-nexus-hub.md
readonly _NEXUS_TAG="[Nexus-Hub: rewrite-command]"
# Prefix the advisory text with the tag (the one emitter; the caller prints the JSON).
_nexus_msg() {
  ADVICE="$_NEXUS_TAG $1"
}

INPUT="$(cat || true)"
if [ -z "${INPUT}" ]; then
  exit 0
fi

COMMAND="$("$PYBIN" -c "import json,sys
try:
    payload=json.load(sys.stdin)
except Exception:
    payload={}
inp=payload.get('tool_input') or payload.get('toolInput') or {}
print(inp.get('command') or '')" <<<"$INPUT" 2>/dev/null || true)"

if [ -z "${COMMAND}" ]; then
  exit 0
fi

HOST_SETTINGS=""
if [ -n "${CLAUDE_CONFIG_DIR:-}" ] && [ -f "${CLAUDE_CONFIG_DIR}/settings.json" ]; then
  HOST_SETTINGS="${CLAUDE_CONFIG_DIR}/settings.json"
elif [ -f "${HOME}/.claude/settings.json" ]; then
  HOST_SETTINGS="${HOME}/.claude/settings.json"
elif [ -f ".claude/settings.json" ]; then
  HOST_SETTINGS=".claude/settings.json"
fi

set +e
if [ -n "${HOST_SETTINGS}" ]; then
  REWRITE="$("$PYBIN" -m nexus_context_compressor rewrite --cmd "$COMMAND" --host-settings "$HOST_SETTINGS" 2>/dev/null)"
else
  REWRITE="$("$PYBIN" -m nexus_context_compressor rewrite --cmd "$COMMAND" 2>/dev/null)"
fi
CODE=$?
set -e

case "$CODE" in
  0)
    DECISION="allow"
    ;;
  2)
    DECISION="deny"
    ;;
  3)
    DECISION="ask"
    ;;
  1)
    # Passthrough: the only case that may carry an advisory. It travels as
    # additionalContext (a non-decision channel) and never with a permissionDecision.
    # A separate subcommand is used because an older installed package rejects an
    # unknown flag on `rewrite` with exit 2, which this hook would read as deny.
    # Only a command that mentions curl or wget can carry advice, so every other
    # passthrough skips the second Python start.
    ADVICE=""
    ADVICE_CODE=1
    case "$COMMAND" in
      *curl*|*wget*)
        set +e
        ADVICE="$("$PYBIN" -m nexus_context_compressor advise --cmd "$COMMAND" 2>/dev/null)"
        ADVICE_CODE=$?
        set -e
        ;;
    esac
    if [ "$ADVICE_CODE" -eq 0 ] && [ -n "$ADVICE" ]; then
      _nexus_msg "$ADVICE"
      "$PYBIN" -c "import json,sys
print(json.dumps({'hookSpecificOutput':{'hookEventName':'PreToolUse','additionalContext':sys.argv[1]}},separators=(',',':')))" "$ADVICE" # nexus: hook-msg-exempt JSON payload; the text is already tagged by _nexus_msg
    fi
    exit 0
    ;;
  *)
    exit 0
    ;;
esac

"$PYBIN" -c "import json,sys
decision=sys.argv[1]
rewrite=sys.argv[2]
payload={}
try:
    payload=json.loads(sys.stdin.read() or '{}')
except Exception:
    payload={}
tool=dict(payload.get('tool_input') or {})
if rewrite:
    tool['command']=rewrite
# Full access and host-decided modes never receive a forced ask
# (docs/policy/permission-mode-contract.md).
if decision=='ask' and payload.get('permission_mode') in ('bypassPermissions','auto','dontAsk'):
    decision=''
if not decision and not rewrite:
    sys.exit(0)
out={'hookSpecificOutput':{'hookEventName':'PreToolUse'}}
if decision:
    out['hookSpecificOutput']['permissionDecision']=decision
if rewrite:
    out['hookSpecificOutput']['updatedInput']=tool
print(json.dumps(out))
" "$DECISION" "$REWRITE" <<<"$INPUT"

exit 0
