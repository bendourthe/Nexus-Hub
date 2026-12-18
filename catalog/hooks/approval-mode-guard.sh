#!/usr/bin/env bash
# Approval Mode Guard - PreToolUse Hook
# Blocks an agent tool call that changes the approval mode or writes the files that
# hold it. Part of Nexus-Hub.
#
# How it works:
#   The host pipes the tool payload as JSON to stdin before each tool call. This
#   script exits 2 with a plain message when the call
#     - runs `nexus-hub settings` or `nexus_hub_cli.py settings` with set, reset or
#       remove-override for `approvals` or `posture`,
#     - invokes approval_mode.py to write (init-default, .write(), an import),
#     - changes approvals.json, approvals-counter.dat, runs/.secret or
#       settings-panel-token.json, or
#     - sets NEXUS_SETTINGS_PANEL_NONCE, or
#     - runs `nexus-hub settings` with set, reset or remove-override for `fast`, or
#       changes session-defaults.json or ~/.nexus-hub/preferences.json, which hold the
#       Nexus Fast value (turning Fast on raises cost).
#   A file-write tool aimed at one of those files is blocked the same way.
#
# This is a declared exception to docs/policy/permission-mode-contract.md: it does
# NOT step aside under permission_mode "bypassPermissions", because it protects the
# switch that decides friction and deferring to the mode it guards would be circular.
# It is a security gate and does not honor NEXUS_HOOK_PROFILE=minimal or
# NEXUS_DISABLED_HOOKS. A person typing the command in their own terminal is not a
# tool call, so the guard never sees it. Contract: docs/policy/approval-modes.md.

set -euo pipefail

readonly _NEXUS_TAG="[Nexus-Hub: approval-mode-guard]"

# The one emitter: every message starts with the Nexus-Hub source label. The guard
# only ever prints fixed text, so no echoed value can forge a second tagged line.
_nexus_msg() {
  printf '%s %s\n' "$_NEXUS_TAG" "$1" >&2
}

_block() {
  _nexus_msg "BLOCKED: $1"
  _nexus_msg "Change the approval mode yourself in a terminal (nexus-hub settings set approvals <mode>) or in the Nexus Hub settings panel; an agent session may not."
  exit 2
}

# Fast mode raises cost, so an agent session may not turn it on: it is blocked the same way, with its own advice.
_block_fast() {
  _nexus_msg "BLOCKED: $1"
  _nexus_msg "Turn Fast mode on yourself in a terminal (nexus-hub settings set fast on) or in the Nexus Hub settings panel; an agent session may not."
  exit 2
}

INPUT=$(cat)
[ -n "$INPUT" ] || exit 0

TOOL_NAME=""
COMMAND=""
FILE_PATH=""
PARSED=0

_python() {
  if command -v python3 >/dev/null 2>&1; then printf 'python3'; elif command -v python >/dev/null 2>&1; then printf 'python'; fi
}

if command -v jq >/dev/null 2>&1 && printf '%s' "$INPUT" | jq -e 'type == "object"' >/dev/null 2>&1; then
  TOOL_NAME=$(printf '%s' "$INPUT" | jq -r '(.tool_name // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  COMMAND=$(printf '%s' "$INPUT" | jq -r '(.tool_input.command // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  FILE_PATH=$(printf '%s' "$INPUT" | jq -r '(.tool_input.file_path // .tool_input.path // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  PARSED=1
else
  _PY=$(_python)
  if [ -n "$_PY" ]; then
    _OUT=$(printf '%s' "$INPUT" | "$_PY" -c '
import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    sys.exit(3)
if not isinstance(d, dict):
    sys.exit(3)
t = d.get("tool_input") if isinstance(d.get("tool_input"), dict) else {}
def s(v):
    return v if isinstance(v, str) else ""
print(s(d.get("tool_name")))
print(s(t.get("command")).replace("\n", " "))
print(s(t.get("file_path")) or s(t.get("path")))' 2>/dev/null) && PARSED=1 || PARSED=0
    if [ "$PARSED" = 1 ]; then
      TOOL_NAME=$(printf '%s\n' "$_OUT" | sed -n '1p')
      COMMAND=$(printf '%s\n' "$_OUT" | sed -n '2p')
      FILE_PATH=$(printf '%s\n' "$_OUT" | sed -n '3p')
    fi
  fi
fi
# A payload that cannot be parsed is searched as raw text, so a plainly
# mode-changing command in it still blocks while unrelated work is not stopped.
if [ "$PARSED" = 0 ]; then COMMAND=$INPUT; fi

_norm() { printf '%s' "${1//\\//}"; }

# runs/git-grants holds the git guard's sealed one-time grants (v4.15.28): only the user-prompt
# hook may write one, so an agent tool call that changes it is blocked like the secret itself.
PROTECTED='(approvals\.json|approvals-counter.dat|runs/\.secret|runs/git-grants|settings-panel-token\.json)'
# session-defaults.json carries fastMode for the relay; preferences.json carries default_fast: either one turns Fast on.
FAST_FILES='(session-defaults\.json|nexus-hub/preferences\.json)'
MUTATION='(^|[^[:alnum:]_-])(rm|rmdir|del|erase|mv|move|move-item|cp|copy|copy-item|ren|rename|rename-item|remove-item|set-content|add-content|out-file|new-item|clear-content|tee|truncate|dd|install|ni|ri|mi|sc|ac|shred|unlink|ln|chmod|attrib|icacls|write_text|write_bytes)([^[:alnum:]_-]|$)'

if [ -n "$COMMAND" ]; then
  CMD=$(_norm "$COMMAND")
  if grep -qiE '(nexus-hub(\.cmd|\.ps1)?|nexus_hub_cli\.py)[^;&|]*[[:space:]]settings[[:space:]][^;&|]*(set|reset|remove-override)[[:space:]][^;&|]*(approvals|posture)' <<<"$CMD"; then
    _block "this command changes the approvals or posture setting"
  fi
  # Quotes are dropped first, so settings set 'fast' on is read as settings set fast on.
  CMD_BARE=${CMD//[\"\']/}
  if grep -qiE '(nexus-hub(\.cmd|\.ps1)?|nexus_hub_cli\.py)[^;&|]*[[:space:]]settings[[:space:]][^;&|]*(set|reset|remove-override)[[:space:]]+([^;&|]*[[:space:]])?fast([^A-Za-z0-9_-]|$)' <<<"$CMD_BARE"; then
    _block_fast "this command changes the Fast mode setting"
  fi
  # A bare preferences.json counts when the same command names the hub folder (cd ~/.nexus-hub && ... > preferences.json).
  if grep -qiE "$FAST_FILES" <<<"$CMD" || { grep -qiE 'preferences\.json' <<<"$CMD" && grep -qiE '(\.nexus-hub|NEXUS_HUB_HOME)' <<<"$CMD"; }; then
    if grep -qiE "$MUTATION" <<<"$CMD" \
      || grep -qiE ">>?[[:space:]]*[^[:space:]]*($FAST_FILES|preferences\.json)" <<<"$CMD" \
      || grep -qiE 'sed[[:space:]]+-i' <<<"$CMD" \
      || grep -qiE "open\([^)]*['\"][wax+]" <<<"$CMD"; then
      _block_fast "this command changes a file that holds the Nexus Fast value"
    fi
  fi
  if grep -qiE 'approval_mode' <<<"$CMD" && grep -qiE '(init-default|init_default|\.write\(|(import|from)[[:space:]]+approval_mode)' <<<"$CMD"; then
    _block "this command writes the approval mode through approval_mode.py"
  fi
  if grep -qiE "$PROTECTED" <<<"$CMD"; then
    if grep -qiE "$MUTATION" <<<"$CMD" \
      || grep -qiE ">>?[[:space:]]*[^[:space:]]*$PROTECTED" <<<"$CMD" \
      || grep -qiE 'sed[[:space:]]+-i' <<<"$CMD" \
      || grep -qiE "open\([^)]*['\"][wax+]" <<<"$CMD"; then
      _block "this command changes a file that holds the approval mode or its seal"
    fi
  fi
  if grep -qiE 'NEXUS_SETTINGS_PANEL_NONCE' <<<"$CMD"; then
    _block "this command sets the settings panel nonce"
  fi
fi

case "$TOOL_NAME" in
  Write|Edit|MultiEdit|NotebookEdit|ApplyPatch|apply_patch|write_file|edit_file|create_file|str_replace_editor)
    if [ -n "$FILE_PATH" ]; then
      TARGET=$(_norm "$FILE_PATH")
      if grep -qiE '(^|/)runs/(\.secret$|git-grants/)' <<<"$TARGET" \
        || { grep -qiE '(^|/)(approvals\.json|approvals-counter.dat|settings-panel-token\.json)$' <<<"$TARGET" \
             && { grep -qiE '(^|/)\.nexus-hub/' <<<"$TARGET" \
                  || { [ -n "${NEXUS_HUB_HOME:-}" ] && case "$TARGET" in "$(_norm "$NEXUS_HUB_HOME")"/*) true ;; *) false ;; esac; }; }; }; then
        _block "refusing to write a file that holds the approval mode or its seal"
      fi
      if grep -qiE '(^|/)(session-defaults\.json|preferences\.json)$' <<<"$TARGET" \
        && { grep -qiE '(^|/)\.nexus-hub/' <<<"$TARGET" \
             || { [ -n "${NEXUS_HUB_HOME:-}" ] && case "$TARGET" in "$(_norm "$NEXUS_HUB_HOME")"/*) true ;; *) false ;; esac; }; }; then
        _block_fast "refusing to write a file that holds the Nexus Fast value"
      fi
    fi
    ;;
esac

exit 0
