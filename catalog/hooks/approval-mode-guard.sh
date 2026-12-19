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
#     - (v4.16.8) changes a file that decides whether the live relay believes a grant: the
#       window's public key and the grants folder (live-effort/control), the relay config and
#       launcher folders (live-effort/claude-* and codex-*), the installed relay runtime
#       (live-effort/runtime-*), live-approvals.json, the installed relay script
#       (out/liveEffortProxy.js, out/grants.js), or the editor launch settings
#       claudeCode.claudeProcessWrapper and chatgpt.cliExecutable.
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

# The live relay (v4.16.8): a looser Fast or approval value reaches open chats only through a grant signed in the
# extension host, so an agent that could swap the public key, drop a record, point a launch setting at its own
# program or edit the relay would defeat the check. These paths are blocked like the mode files.
_block_live() {
  _nexus_msg "BLOCKED: $1"
  _nexus_msg "Change the live relay settings yourself in the Nexus Hub settings panel; an agent session may not."
  exit 2
}

INPUT=$(cat)
[ -n "$INPUT" ] || exit 0

TOOL_NAME=""
COMMAND=""
FILE_PATH=""
TOOL_TEXT=""
PARSED=0

_python() {
  if command -v python3 >/dev/null 2>&1; then printf 'python3'; elif command -v python >/dev/null 2>&1; then printf 'python'; fi
}

if command -v jq >/dev/null 2>&1 && printf '%s' "$INPUT" | jq -e 'type == "object"' >/dev/null 2>&1; then
  TOOL_NAME=$(printf '%s' "$INPUT" | jq -r '(.tool_name // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  COMMAND=$(printf '%s' "$INPUT" | jq -r '(.tool_input.command // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  FILE_PATH=$(printf '%s' "$INPUT" | jq -r '(.tool_input.file_path // .tool_input.path // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  TOOL_TEXT=$(printf '%s' "$INPUT" | jq -r '[(.tool_input.content? // empty), (.tool_input.new_string? // empty), (.tool_input.old_string? // empty), (.tool_input.edits? | if type == "array" then .[] | ((.new_string? // empty), (.old_string? // empty)) else empty end)] | map(select(type == "string")) | join(" ")' 2>/dev/null | tr '\n' ' ' || true)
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
print(s(t.get("file_path")) or s(t.get("path")))
edits = t.get("edits") if isinstance(t.get("edits"), list) else []
print(" ".join([s(t.get("content")), s(t.get("new_string")), s(t.get("old_string"))] + [s(e.get(k)) for e in edits if isinstance(e, dict) for k in ("new_string", "old_string")]).replace("\n", " "))' 2>/dev/null) && PARSED=1 || PARSED=0
    if [ "$PARSED" = 1 ]; then
      TOOL_NAME=$(printf '%s\n' "$_OUT" | sed -n '1p')
      COMMAND=$(printf '%s\n' "$_OUT" | sed -n '2p')
      FILE_PATH=$(printf '%s\n' "$_OUT" | sed -n '3p')
      TOOL_TEXT=$(printf '%s\n' "$_OUT" | sed -n '4p')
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
# v4.16.8: the live relay's trust paths and the editor launch settings that start it.
LIVE_FILES='(live-effort/(control|runtime-|claude-|codex-)|live-effort/?([^A-Za-z0-9_/.-]|$)|live-effort[. ]+(/|$)|\.nexus-hub[^[:space:]]*~[0-9]|live-approvals\.json|\.nexus-hub/scripts/lib/settings_control/catalog\.json|nexus-hub\.nexus-hub-settings-)'
# Writes a script can make without any of the shell verbs above (node, python, .NET), and a redirect to a bare file name.
WRITE_APIS='(writeFileSync|writeFile|appendFile|copyFile|copyFileSync|cpSync|linkSync|symlinkSync|renameSync|unlinkSync|rmSync|createWriteStream|os\.replace|os\.rename|os\.remove|shutil\.|WriteAllText|WriteAllBytes|\.write\()'
# Programs that write a file without a verb from the list above (downloads, archives, links, in-place editors).
WRITE_CMDS='(^|[^[:alnum:]_-])(curl|wget|link|mklink|fsutil|xcopy|robocopy|tar|unzip|rsync|7z|perl|patch)([^[:alnum:]_-]|$)'
REDIRECT_ANY='(^|[^0-9&>])>>?([^&]|$)'
LIVE_KEYS='(claudeCode\.claudeProcessWrapper|chatgpt\.cliExecutable)'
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
  if grep -qiE "$LIVE_FILES" <<<"$CMD"; then
    if grep -qiE "$MUTATION" <<<"$CMD" \
      || grep -qiE "$WRITE_APIS" <<<"$CMD" \
      || grep -qiE "$WRITE_CMDS" <<<"$CMD" \
      || grep -qiE "$REDIRECT_ANY" <<<"$CMD" \
      || grep -qiE 'sed[[:space:]]+-i' <<<"$CMD" \
      || grep -qiE "open\([^)]*['\"][wax+]" <<<"$CMD"; then
      _block_live "this command changes a file that decides whether the live relay believes a grant"
    fi
  fi
  if grep -qiE "$LIVE_KEYS" <<<"$CMD"; then
    if grep -qiE "$MUTATION" <<<"$CMD" \
      || grep -qiE "$WRITE_APIS" <<<"$CMD" \
      || grep -qiE '>>?[[:space:]]*[^[:space:]]*\.json' <<<"$CMD" \
      || grep -qiE 'sed[[:space:]]+-i' <<<"$CMD" \
      || grep -qiE "open\([^)]*['\"][wax+]" <<<"$CMD" \
      || grep -qiE '(config|settings)[[:space:]]+(update|set)|jq[[:space:]]' <<<"$CMD"; then
      _block_live "this command changes the editor setting that starts the live relay"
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
      # Dot segments, doubled slashes and an existing link are resolved first, so a spelled-out detour reads as the real path.
      TARGET_N=$TARGET
      if command -v realpath >/dev/null 2>&1; then TARGET_N=$(_norm "$(realpath -m -- "$TARGET" 2>/dev/null || printf '%s' "$TARGET")"); fi
      # A trailing dot or space on a folder name and a Windows short name (LIVE-E~1) reach the same folder.
      TARGET_N=$(printf '%s' "$TARGET_N" | sed -E 's#[. ]+/#/#g; s#[. ]+$##')
      if grep -qiE '(^|/)\.nexus-hub/.*~[0-9]' <<<"$TARGET_N" \
        || grep -qiE '(^|/)nexus-hub\.nexus-hub-settings-[^/]*/' <<<"$TARGET_N" \
        || grep -qiE '(^|/)live-effort/(control|runtime-|claude-|codex-)' <<<"$TARGET_N" \
        || grep -qiE '(^|/)live-effort/?$' <<<"$TARGET_N" \
        || grep -qiE '(^|/)live-approvals\.json$' <<<"$TARGET_N" \
        || grep -qiE '(^|/)\.nexus-hub/scripts/lib/settings_control/catalog\.json$' <<<"$TARGET_N" \
        || false; then
        _block_live "refusing to write a file that decides whether the live relay believes a grant"
      fi
      # An editor settings file: refuse an edit that names the launch settings the relay starts from.
      TEXT_N=$(printf '%s' "${TOOL_TEXT//\\//}" | sed -E 's#//+#/#g')
      if grep -qiE '(^|/)settings\.json$' <<<"$TARGET" && { grep -qiE "$LIVE_KEYS" <<<"$TOOL_TEXT" || grep -qiE "$LIVE_FILES" <<<"$TEXT_N"; }; then
        _block_live "refusing to write the editor setting that starts the live relay"
      fi
    fi
    ;;
esac

exit 0
