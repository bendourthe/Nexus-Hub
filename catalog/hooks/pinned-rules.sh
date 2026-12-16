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

INPUT=$(cat 2>/dev/null || true)
[ -n "$INPUT" ] || exit 0

_find_python() {
  local candidate
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
      && "$candidate" -c 'import sys; sys.exit(sys.version_info[0] < 3)' >/dev/null 2>&1; then
      printf '%s' "$candidate"
      return 0
    fi
  done
  return 1
}

PY=""
if ! command -v jq >/dev/null 2>&1; then
  PY=$(_find_python) || exit 0
fi

# Print one top-level string field of the payload, or nothing.
_field() {
  if [ -z "$PY" ]; then
    printf '%s' "$INPUT" | jq -r --arg k "$1" 'if type == "object" and (.[$k] | type) == "string" then .[$k] else empty end' 2>/dev/null
  else
    printf '%s' "$INPUT" | "$PY" -c 'import json, sys
try:
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    value = data.get(sys.argv[1]) if isinstance(data, dict) else None
except Exception:
    sys.exit(0)
if isinstance(value, str):
    sys.stdout.buffer.write(value.encode("utf-8"))' "$1" 2>/dev/null
  fi
}

EVENT=$(_field hook_event_name) || exit 0
SESSION_ID=$(_field session_id) || exit 0

[[ "$SESSION_ID" =~ ^[A-Za-z0-9_-]+$ ]] || exit 0

PIN_DIR="${NEXUS_HUB_HOME:-${HOME:-}/.nexus-hub}/state/pins"
[ -n "${NEXUS_HUB_HOME:-${HOME:-}}" ] || exit 0
STORE="$PIN_DIR/$SESSION_ID.txt"

SECRET_PATTERNS=(
  'AKIA[0-9A-Z]{16}:::AWS Access Key ID'
  'sk-[a-zA-Z0-9]{20,}:::API key (sk- prefix)'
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

# Print the description of the first secret pattern the text matches.
_secret_match() {
  local entry
  for entry in "${SECRET_PATTERNS[@]}"; do
    if grep -qE -e "${entry%%:::*}" <<<"$1" 2>/dev/null; then
      printf '%s' "${entry##*:::}"
      return 0
    fi
  done
  if grep -qiE -e "$ASSIGN_RE" <<<"$1" 2>/dev/null; then
    printf '%s' "password, secret, or token assignment"
    return 0
  fi
  return 1
}

_pin() {
  local prompt lead rule found
  prompt=$(_field prompt)
  lead="${prompt#"${prompt%%[![:space:]]*}"}"
  lead="${lead%%$'\n'*}"
  lead="${lead%$'\r'}"
  [[ "$lead" =~ ^\#[Pp][Ii][Nn][[:space:]]+(.*)$ ]] || return 0
  rule="${BASH_REMATCH[1]}"
  rule="${rule%"${rule##*[![:space:]]}"}"
  [ -n "$rule" ] || return 0

  if found=$(_secret_match "$rule"); then
    printf 'A pin was not saved: the text matches a secret pattern (%s). Secrets are never stored in the pin store.\n' "$found"
    return 0
  fi
  if ! (umask 077; mkdir -p -- "$PIN_DIR") 2>/dev/null \
    || ! { printf '%s\n' "$rule" >>"$STORE"; } 2>/dev/null; then
    printf 'The pin was not saved: the pin store could not be written.\n'
    return 0
  fi
  find "$PIN_DIR" -maxdepth 1 -type f -name '*.txt' -mtime +"$MAX_AGE_DAYS" -delete 2>/dev/null || true
  printf 'Pinned rule recorded for this session: %s\n' "$rule"
}

_restore() {
  local source header out line count=0 omitted=0 rules
  source=$(_field source)
  [ "$source" = "compact" ] || return 0
  [ -f "$STORE" ] || return 0
  rules=$(tr -d '\r' <"$STORE" | awk 'NF && !seen[$0]++') || return 0
  [ -n "$rules" ] || return 0
  header='Rules the user pinned earlier in this session, restored after compaction:'
  out="$header"
  while IFS= read -r line; do
    # Reserve room for a final omitted-count line.
    if [ $(( ${#out} + ${#line} + 3 + 60 )) -gt "$MAX_OUTPUT" ]; then
      omitted=$((omitted + 1))
    else
      out+=$'\n'"- $line"
      count=$((count + 1))
    fi
  done <<<"$rules"
  if [ "$omitted" -gt 0 ]; then
    out+=$'\n'"- ($omitted more pinned rules omitted to stay within the context size limit)"
  fi
  printf '%s\n' "$out"
}

case "$EVENT" in
  UserPromptSubmit) _pin ;;
  SessionStart) _restore ;;
esac
exit 0
