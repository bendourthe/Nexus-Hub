#!/usr/bin/env bash
# Pinned Rules - UserPromptSubmit and SessionStart hook for Claude Code.
# Part of Nexus-Hub (v4.16.0).
#
# Why this exists:
#   `/compact` (manual or automatic) rewrites the conversation, and a rule the
#   user stated early can be lost. This hook keeps rules the user pins
#   explicitly and puts them back after every compaction.
#
# Behavior:
#   UserPromptSubmit: a prompt whose first non-space characters are `#pin `
#     (case-insensitive) pins the rest of that first line as a rule. The rule is
#     appended to a per-session store and one line of context is printed. A rule
#     that matches a secret pattern is NOT stored. The prompt is never blocked.
#   SessionStart with source `compact`: prints the stored rules for the session
#     as plain facts (the host adds stdout to the model's context). Any other
#     source prints nothing.
#
# Store:
#   ${NEXUS_HUB_HOME:-$HOME/.nexus-hub}/state/pins/<session_id>.txt, one rule per
#   line, outside any repository and never committed. On POSIX the directory is
#   created owner-only (mode 0700). On Windows the directory inherits the
#   user-profile ACL; no extra ACL is applied. Pins never leave the machine.
#   A session_id that is not letters, digits, '-' or '_' stores nothing, so it
#   cannot escape the directory. Store files older than 7 days are deleted on the
#   next pin.
#
# Secret refusal:
#   The patterns below are a copy of SECRET_PATTERNS in secret-scan.sh. Keep the
#   two lists in step.
#
# Controls (checked on every invocation):
#   Disable by name:   export NEXUS_DISABLED_HOOKS=pinned-rules
#   Skip advisory:     export NEXUS_HOOK_PROFILE=minimal
#
# Always exits 0: a hook failure must never block the user's prompt.

set -uo pipefail
trap 'exit 0' ERR

_HOOK_NAME="pinned-rules"
case ",${NEXUS_DISABLED_HOOKS:-}," in
  *",$_HOOK_NAME,"*) exit 0 ;;
esac
if [ "${NEXUS_HOOK_PROFILE:-}" = "minimal" ]; then exit 0; fi

readonly MAX_OUTPUT=10000
readonly MAX_AGE_DAYS=7
readonly MAX_RULE_CHARS=1000

# Nexus-Hub source label: every message this hook prints starts with the tag.
readonly _NEXUS_TAG="[Nexus-Hub: pinned-rules]"
# Print the tag and the message to stdout (context the agent reads); every
# further argument is a continuation line printed as is.
_nexus_msg() {
  local line
  printf '%s %s\n' "$_NEXUS_TAG" "$1"
  shift
  for line in "$@"; do printf '%s\n' "$line"; done
}

INPUT=$(cat 2>/dev/null || true)
[ -n "$INPUT" ] || exit 0

# Early exit before any parser starts: only a payload that mentions a pin or a
# compact source can need work. This keeps the common prompt to one cheap match.
case "$INPUT" in
  *'#'[Pp][Ii][Nn]*|*'"compact"'*) ;;
  *) exit 0 ;;
esac

_find_python() {
  local candidate
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
      && "$candidate" -c 'import sys; sys.exit(sys.version_info[0] < 3)' >/dev/null 2>&1; then
      printf '%s' "$candidate" # nexus: hook-msg-exempt data returned to the caller, not a message
      return 0
    fi
  done
  return 1
}

PY=""
if ! command -v jq >/dev/null 2>&1; then
  PY=$(_find_python) || exit 0
fi

# Read every needed field in ONE launch. Output: event, session_id and source on
# one line each, then the prompt (which may span lines) to the end. Nothing is
# printed when the payload is not an object or a short field holds a newline.
# shellcheck disable=SC2016 # the jq program is literal text; $f is a jq variable
JQ_PROGRAM='def s: if type == "string" then . else "" end;
  if type != "object" then empty else
    [(.hook_event_name | s), (.session_id | s), (.source | s)] as $f
    | if any($f[]; test("\n")) then empty else ($f[], (.prompt | s)) end
  end'
PY_PROGRAM='import json, sys
try:
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
except Exception:
    sys.exit(0)
if not isinstance(data, dict):
    sys.exit(0)
def s(key):
    value = data.get(key)
    return value if isinstance(value, str) else ""
head = [s("hook_event_name"), s("session_id"), s("source")]
if any("\n" in item for item in head):
    sys.exit(0)
sys.stdout.buffer.write("\n".join(head + [s("prompt")]).encode("utf-8"))'
# jq.exe on Windows ends every output line with CRLF; carriage returns are
# stripped so the jq and python paths yield the same text (only the first prompt
# line is ever used, and _pin strips a trailing CR from it anyway).
_parse() {
  if [ -z "$PY" ]; then
    printf '%s' "$INPUT" | jq -r "$JQ_PROGRAM" 2>/dev/null | tr -d '\r' # nexus: hook-msg-exempt parser input, not a message
  else
    printf '%s' "$INPUT" | "$PY" -c "$PY_PROGRAM" 2>/dev/null | tr -d '\r' # nexus: hook-msg-exempt parser input, not a message
  fi
}

PARSED=$(_parse) || exit 0
[ -n "$PARSED" ] || exit 0
{
  IFS= read -r EVENT || true
  IFS= read -r SESSION_ID || true
  IFS= read -r SOURCE || true
  PROMPT=$(cat) || true
} <<<"$PARSED"

[[ "$SESSION_ID" =~ ^[A-Za-z0-9_-]+$ ]] || exit 0

PIN_DIR="${NEXUS_HUB_HOME:-${HOME:-}/.nexus-hub}/state/pins"
[ -n "${NEXUS_HUB_HOME:-${HOME:-}}" ] || exit 0
STORE="$PIN_DIR/$SESSION_ID.txt"

SECRET_PATTERNS=(
  'AKIA[0-9A-Z]{16}:::AWS Access Key ID'
  'sk-[a-zA-Z0-9]{20,}:::API key (sk- prefix)'
  'sk-ant-[A-Za-z0-9_-]{20,}:::Anthropic API key'
  'AIza[0-9A-Za-z_-]{35}:::Google API key'
  'ghp_[a-zA-Z0-9]{36,}:::GitHub Personal Access Token'
  'gho_[a-zA-Z0-9]{36,}:::GitHub OAuth Token'
  'ghs_[a-zA-Z0-9]{36,}:::GitHub Server Token'
  'ghr_[a-zA-Z0-9]{36,}:::GitHub Refresh Token'
  'xoxb-[0-9a-zA-Z-]{20,}:::Slack Bot Token'
  'xoxp-[0-9a-zA-Z-]{20,}:::Slack User Token'
  'xoxa-[0-9a-zA-Z-]{20,}:::Slack App Token'
  '-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----:::private key'
)
ASSIGN_RE="(password|secret|token|api_key|apikey|auth_token|access_token)[[:space:]]*[:=][[:space:]]*[\"'][^\"']{8,}"
ASSIGN_UNQUOTED_RE="[A-Za-z0-9_]*(key|token|secret|password)[A-Za-z0-9_]*=[^[:space:]\"']{16,}"

# Print the description of the first secret pattern the text matches.
_secret_match() {
  local entry
  for entry in "${SECRET_PATTERNS[@]}"; do
    if grep -qE -e "${entry%%:::*}" <<<"$1" 2>/dev/null; then
      printf '%s' "${entry##*:::}" # nexus: hook-msg-exempt data returned to the caller, not a message
      return 0
    fi
  done
  if grep -qiE -e "$ASSIGN_RE" <<<"$1" 2>/dev/null; then
    printf '%s' "password, secret, or token assignment" # nexus: hook-msg-exempt data returned to the caller, not a message
    return 0
  fi
  if grep -qiE -e "$ASSIGN_UNQUOTED_RE" <<<"$1" 2>/dev/null; then
    printf '%s' "unquoted key, secret, or token assignment" # nexus: hook-msg-exempt data returned to the caller, not a message
    return 0
  fi
  return 1
}

# Delete store files older than MAX_AGE_DAYS.
_prune() {
  find "$PIN_DIR" -maxdepth 1 -type f -name '*.txt' -mtime +"$MAX_AGE_DAYS" -delete 2>/dev/null || true
}

_pin() {
  local prompt lead rule found
  prompt=$PROMPT
  lead="${prompt#"${prompt%%[![:space:]]*}"}"
  lead="${lead%%$'\n'*}"
  lead="${lead%$'\r'}"
  [[ "$lead" =~ ^\#[Pp][Ii][Nn][[:space:]]+(.*)$ ]] || return 0
  rule="${BASH_REMATCH[1]}"
  rule="${rule%"${rule##*[![:space:]]}"}"
  [ -n "$rule" ] || return 0

  if [ "${#rule}" -gt "$MAX_RULE_CHARS" ]; then
    _nexus_msg "A pin was not saved: the rule is longer than $MAX_RULE_CHARS characters. Pin a shorter rule."
    return 0
  fi
  if found=$(_secret_match "$rule"); then
    _nexus_msg "A pin was not saved: the text matches a secret pattern ($found). Secrets are never stored in the pin store."
    return 0
  fi
  if ! (umask 077; mkdir -p -- "$PIN_DIR") 2>/dev/null \
    || ! { printf '%s\n' "$rule" >>"$STORE"; } 2>/dev/null; then
    _nexus_msg "The pin was not saved: the pin store could not be written."
    return 0
  fi
  _prune
  _nexus_msg "Pinned rule recorded for this session: $rule"
}

_restore() {
  local header size line omitted=0 rules
  local -a body=()
  [ "$SOURCE" = "compact" ] || return 0
  [ -f "$STORE" ] || return 0
  rules=$(tr -d '\r' <"$STORE" | awk 'NF && !seen[$0]++') || return 0
  [ -n "$rules" ] || return 0
  header='Rules the user pinned earlier in this session, restored after compaction:'
  size=$(( ${#_NEXUS_TAG} + 1 + ${#header} ))
  while IFS= read -r line; do
    # Reserve room for a final omitted-count line.
    if [ $(( size + ${#line} + 3 + 90 )) -gt "$MAX_OUTPUT" ]; then
      omitted=$((omitted + 1))
    else
      body+=("- $line")
      size=$(( size + ${#line} + 3 ))
    fi
  done <<<"$rules"
  if [ "$omitted" -gt 0 ]; then
    body+=("- ($omitted more pinned rules omitted to stay within the context size limit)")
  fi
  _nexus_msg "$header" "${body[@]}"
  _prune
}

case "$EVENT" in
  UserPromptSubmit) _pin ;;
  SessionStart) _restore ;;
esac
exit 0
