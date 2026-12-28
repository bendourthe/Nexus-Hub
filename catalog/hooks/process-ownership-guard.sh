#!/usr/bin/env bash
# Process Ownership Guard - PreToolUse Hook for Claude Code
# Blocks commands that terminate a process selected by name or port.
# Part of Nexus-Hub
#
# How it works:
#   Claude Code pipes JSON to stdin before each Bash or PowerShell tool call.
#   This script extracts tool_input.command and exits 2 (block) when the command
#   kills by name, or kills a PID it resolved from a name or a port. A literal
#   PID, the session's own child ($! or Start-Process -PassThru), and a PID read
#   from a file are allowed. The rule it backs:
#   catalog/rules/process/dev-server-safety.md.
#
# Limitation (read this before trusting it): these are fixed patterns matched
# against the RAW command string, not an argv decomposition. A script file, a
# variable holding the command name, an alias, or an unlisted tool evades them.
# This hook reduces accidents and is defense-in-depth, NOT a boundary. See the
# "Limits and Honest Boundaries" section of
# catalog/skills/security-operations/agentic-endpoint-hardening/SKILL.md.
#
# Text that only names a command is not run: heredoc and PowerShell here-string
# bodies that write a file warn and allow, and a quoted argument with spaces is
# ignored unless a shell executes it (bash -c, powershell, cmd /c, ssh) or it
# holds a command substitution.
#
# Disable for a session: export NEXUS_DISABLED_HOOKS=process-ownership-guard
# Skip non-essential hooks: export NEXUS_HOOK_PROFILE=minimal
# Full access (permission_mode "bypassPermissions") warns and allows, per
# docs/policy/permission-mode-contract.md.

set -euo pipefail

_HOOK_NAME="process-ownership-guard"
case ",${NEXUS_DISABLED_HOOKS:-}," in
  *",$_HOOK_NAME,"*) exit 0 ;;
esac
if [ "${NEXUS_HOOK_PROFILE:-}" = "minimal" ]; then exit 0; fi

# --- Nexus-Hub source label ---
# Decision record:
# docs/decisions/implemented/tooling/2026-10-30-hook-messages-name-nexus-hub.md
readonly _NEXUS_TAG="[Nexus-Hub: process-ownership-guard]"
_nexus_esc() {
  local s=$1 ctrl i c r
  ctrl=$'\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d\x0e\x0f\x10\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f\x7f'
  for ((i = 0; i < ${#ctrl}; i++)); do
    c=${ctrl:i:1}
    case $c in
      $'\t') r='\t' ;; $'\n') r='\n' ;; $'\r') r='\r' ;; $'\x1b') r='\x1b' ;; $'\x7f') r='\x7f' ;;
      *) printf -v r '%s%02x' '\x' $((i + 1)) ;;
    esac
    s=${s//"$c"/"$r"}
  done
  printf '%s' "$s"
}
_nexus_msg() {
  printf '%s %s\n' "$_NEXUS_TAG" "$1" >&2
}

# --- Read JSON from stdin ---
[ ! -t 0 ] || exit 0
INPUT=$(cat)
if command -v jq >/dev/null 2>&1; then
  COMMAND=$(printf '%s' "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
  TOOL=$(printf '%s' "$INPUT" | jq -r '(.tool_name // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  HOST_MODE=$(printf '%s' "$INPUT" | jq -r 'if type == "object" and (.permission_mode | type) == "string" then .permission_mode else empty end' 2>/dev/null || true)
else
  # Fallback without jq: the same extraction and unescaping git-guardrails uses,
  # so a jq-less host blocks exactly what a jq host blocks.
  COMMAND=$(printf '%s' "$INPUT" | LC_ALL=C grep -oE '"command"[[:space:]]*:[[:space:]]*"([^"\\]|\\.)*"' | head -1 | sed 's/.*"command"[[:space:]]*:[[:space:]]*"//;s/"$//' || true)
  COMMAND=$(printf '%s' "$COMMAND" | sed -e 's/\\\\/\x01/g' -e 's/\\n/\n/g' -e 's/\\t/\t/g' -e 's/\\"/"/g' -e 's/\\r//g' -e 's/\x01/\\/g')
  TOOL=$(printf '%s' "$INPUT" | LC_ALL=C grep -oE '"tool_name"[[:space:]]*:[[:space:]]*"[^"\\]*"' | head -1 | sed 's/.*:[[:space:]]*"//;s/"$//' || true)
  HOST_MODE=""
  if printf '%s' "$INPUT" | LC_ALL=C grep -qE '(^|[{,])[[:space:]]*"permission_mode"[[:space:]]*:[[:space:]]*"bypassPermissions"'; then
    for _py in python3 python; do
      command -v "$_py" >/dev/null 2>&1 || continue
      HOST_MODE=$(printf '%s' "$INPUT" | "$_py" -c 'import json, sys
try:
    payload = json.load(sys.stdin)
    mode = payload.get("permission_mode") if isinstance(payload, dict) else None
    print(mode if isinstance(mode, str) else "")
except (ValueError, TypeError):
    print("")' 2>/dev/null || true)
      break
    done
  fi
fi
HOST_MODE=${HOST_MODE//$'\r'/}
TOOL=${TOOL//$'\r'/}
COMMAND=${COMMAND//$'\r'/}
if [ -z "${COMMAND:-}" ]; then exit 0; fi
# Every pattern needs one of these words, so most commands stop here.
shopt -s nocasematch
_trigger_re='kill|stop-process|spps|terminate|wmic|fuser'
[[ "$COMMAND" =~ $_trigger_re ]] || exit 0
shopt -u nocasematch
PWSH=0
if [ "$TOOL" = "PowerShell" ]; then PWSH=1; fi

# --- Heredoc and here-string bodies ---
# SCAN holds what a shell would run; BODIES holds written file content. A body
# fed to a shell stays in SCAN, and so does an opener whose terminator never
# appears (it was not a heredoc: a shift, or `<<` inside quotes).
SCAN=""
BODIES=""
_split_bodies() {
  local hd_re='(^|[^<])<<-?[[:space:]]*["'"'"']?([A-Za-z_][A-Za-z0-9_.-]*)["'"'"']?'
  local ps_re='@["'"'"'][[:space:]]*$'
  local run_re='(^|[;&|(]|\$\()[[:space:]]*(sudo[[:space:]]+)?([^[:space:];&|"'"'"']*/)?(bash|sh|zsh|dash|pwsh|powershell|ssh|iex|invoke-expression)(\.exe)?([[:space:]"'"'"']|$)'
  local line trimmed delim="" body="" keep=0 nl=$'\n' pending=""
  while IFS= read -r line || [ -n "$line" ]; do
    if [ -n "$body" ]; then
      trimmed="${line#"${line%%[![:space:]]*}"}"
      if [ "$body" = heredoc ] && [ "$trimmed" = "$delim" ]; then
        body=""; BODIES+="$pending"; pending=""; continue
      fi
      if [ "$body" = herestring ] && [ "${trimmed:0:2}" = "$delim" ]; then
        body=""; BODIES+="$pending"; pending=""
        SCAN+="${trimmed:2}$nl"
        continue
      fi
      if [ "$keep" -eq 1 ]; then SCAN+="$line$nl"; else pending+="$line$nl"; fi
      continue
    fi
    SCAN+="$line$nl"
    keep=0
    if [[ "$line" =~ $run_re ]]; then keep=1; fi
    if [[ "$line" =~ $hd_re ]]; then
      delim="${BASH_REMATCH[2]}"
      body=heredoc
    elif [[ "$line" =~ $ps_re ]]; then
      case "$line" in
        *"@'"*) delim="'@" ;;
        *) delim='"@' ;;
      esac
      body=herestring
    fi
  done <<<"$COMMAND"
  SCAN+="$pending"
}

# --- Quoted text and comments ---
# Walks the command once: drops comments, unquotes single words, keeps strings a
# shell executes, keeps only the command substitutions of other strings, and
# blanks the rest. PowerShell does not treat a backslash as an escape.
MASKED=""
_mask_quotes() {
  local rest=$1 out="" pre ch tail content so_far subs
  local next_re=$'^([^"\'#\\\\]*)(["\'#\\\\])(.*)$'
  local sq_re=$'^([^\']*)\'(.*)$'
  local dq_re=$'^(([^"\\\\]|\\\\.)*)"(.*)$'
  local dq_ps_re=$'^(([^"])*)"(.*)$'
  local plain_re=$'^[A-Za-z0-9_./\\\\:@%+=,~${}-]+$'
  local var_re=$'^(.*)"(\\$\\{?[A-Za-z_][A-Za-z0-9_]*(\\[[@*0-9]*\\])?\\}?)"(.*)$'
  local sub_re=$'(\\$\\([^()]*(\\([^()]*\\))?[^()]*\\)|`[^`]*`)(.*)$'
  local run_re=$'(((^|[^A-Za-z0-9_.-])(bash|sh|zsh|dash)(\\.exe)?([[:space:]]+-[A-Za-z]+)*[[:space:]]+-[A-Za-z]*c)|((^|[^A-Za-z0-9_.-])(pwsh|powershell)(\\.exe)?([[:space:]]+-[A-Za-z]+([[:space:]]+[A-Za-z]+)?)*)|(cmd(\\.exe)?([[:space:]]+/[a-z])*[[:space:]]+//?[ck])|(for[[:space:]]+/f[^;&|]*[[:space:]]in[[:space:]]*\\()|((^|[^A-Za-z0-9_-])(eval|iex|invoke-expression))|((^|[;&|[:space:]])ssh([[:space:]]+[^[:space:];&|]+)+))[[:space:]]*$'
  local esc_bt=$'\\`' esc_dollar=$'\\$' bt='`'
  # A quoted bare variable is unquoted first, so it survives inside a quoted
  # substitution such as "$(lsof -ti:"$PORT")".
  while [[ "$rest" =~ $var_re ]]; do
    rest="${BASH_REMATCH[1]}${BASH_REMATCH[2]}${BASH_REMATCH[4]}"
  done
  while [[ "$rest" =~ $next_re ]]; do
    pre=${BASH_REMATCH[1]}
    ch=${BASH_REMATCH[2]}
    tail=${BASH_REMATCH[3]}
    out+="$pre"
    case "$ch" in
      \\)
        if [ "$PWSH" -eq 1 ]; then
          out+="$ch"; rest=$tail
        else
          # An escaped separator is literal text, not a new command.
          case "${tail:0:1}" in
            '|'|';'|'&'|'`') out+="_" ;;
            *) out+="$ch${tail:0:1}" ;;
          esac
          rest=${tail:1}
        fi
        continue
        ;;
      '#')
        if [ -z "$out" ] || [[ "${out: -1}" == [[:space:]\;] ]]; then
          case "$tail" in
            *$'\n'*) rest=$'\n'"${tail#*$'\n'}" ;;
            *) rest="" ;;
          esac
        else
          out+="$ch"
          rest=$tail
        fi
        continue
        ;;
      "'")
        if ! [[ "$tail" =~ $sq_re ]]; then out+="$ch"; rest=$tail; continue; fi
        content=${BASH_REMATCH[1]}
        rest=${BASH_REMATCH[2]}
        ;;
      *)
        if [ "$PWSH" -eq 1 ]; then
          if ! [[ "$tail" =~ $dq_ps_re ]]; then out+="$ch"; rest=$tail; continue; fi
        else
          if ! [[ "$tail" =~ $dq_re ]]; then out+="$ch"; rest=$tail; continue; fi
        fi
        content=${BASH_REMATCH[1]}
        rest=${BASH_REMATCH[3]}
        ;;
    esac
    so_far=$out
    if [[ "$content" =~ $plain_re ]]; then
      out+="$content"
    elif [[ "$so_far" =~ $run_re ]]; then
      out+=" ; $content ; "
    elif [ "$ch" = '"' ]; then
      # Escaped backticks and dollars are literal; in PowerShell every backtick is.
      if [ "$PWSH" -eq 1 ]; then
        content=${content//"$bt"/}
      else
        content=${content//"$esc_bt"/}
        content=${content//"$esc_dollar"/}
      fi
      subs=""
      while [[ "$content" =~ $sub_re ]]; do
        subs+="${BASH_REMATCH[1]} "
        content=${BASH_REMATCH[3]}
      done
      out+="${subs:-\"\"}"
    else
      out+="''"
    fi
  done
  MASKED="$out$rest"
}

# Join the command into one line of ;-separated segments, then rewrite the forms
# that select nothing or only the session's own process.
JOINED=""
_join() {
  local s=$1 line out="" cont_re='(\||&&)[[:space:]]*$'
  local bs_nl=$'\\\n' bt_nl=$'`\n'
  # Quoted patterns: unquoted, a backslash would escape the newline away.
  s=${s//"$bs_nl"/ }
  s=${s//"$bt_nl"/ }
  # One pass over the lines; a trailing pipe or && continues the segment.
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" =~ $cont_re ]]; then out+="$line "; else out+="$line ; "; fi
  done <<<"$s"
  s=${out% ; }
  s=${s//2>&1/ }  # nexus: hook-msg-exempt redirection text being removed, not a write
  s=${s//1>&2/ }  # nexus: hook-msg-exempt redirection text being removed, not a write
  s=${s//>&2/ }  # nexus: hook-msg-exempt redirection text being removed, not a write

  local byid_re='^(.*[^A-Za-z0-9_-])?(get-process|gps)[[:space:]]+-id([[:space:]:].*)?$'
  local probe_re='^(.*[^A-Za-z0-9_-])?(kill|pkill|killall)[[:space:]]+(-0|-l|--help|--version)([[:space:]].*)?$'
  local psid_re='^(.*[^A-Za-z0-9_-])?ps([[:space:]]+-o[[:space:]]+[^[:space:];&|]+)?[[:space:]]+-p[[:space:]]+[^[:space:];&|]+(.*)$'
  local which_re='^(.*[^A-Za-z0-9_-])?(command[[:space:]]+-v|which|type)[[:space:]]+(pkill|killall|taskkill|fuser|kill)([^A-Za-z0-9_-].*)?$'
  local children_re='^(.*[^A-Za-z0-9_-])?pkill[[:space:]]+(-[0-9]+[[:space:]]+)?-P[[:space:]]+[^[:space:];&|]+([[:space:]]*([;&|].*)?)$'
  while [[ "$s" =~ $byid_re ]]; do
    s="${BASH_REMATCH[1]}Get-ProcessById ${BASH_REMATCH[3]}"
  done
  while [[ "$s" =~ $probe_re ]]; do
    s="${BASH_REMATCH[1]}${BASH_REMATCH[2]}-check ${BASH_REMATCH[4]}"
  done
  while [[ "$s" =~ $psid_re ]]; do
    s="${BASH_REMATCH[1]}psbyid${BASH_REMATCH[3]}"
  done
  while [[ "$s" =~ $which_re ]]; do
    s="${BASH_REMATCH[1]}lookup-name ${BASH_REMATCH[4]}"
  done
  while [[ "$s" =~ $children_re ]]; do
    s="${BASH_REMATCH[1]}pkill-children${BASH_REMATCH[3]}"
  done

  # A variable set from $! or Start-Process holds the session's own child.
  local own_re='^(.*[^A-Za-z0-9_])?([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*(\$!|start-process)'
  local rest=$s name use_re
  while [[ "$rest" =~ $own_re ]]; do
    name=${BASH_REMATCH[2]}
    rest=${BASH_REMATCH[1]}
    use_re='^(.*)\$\{?'"$name"'\}?([^A-Za-z0-9_].*)?$'
    while [[ "$s" =~ $use_re ]]; do
      s="${BASH_REMATCH[1]}OWNPID${BASH_REMATCH[2]}"
    done
  done
  JOINED=$s
}

# --- Patterns ---
# CMD anchors a name at command position, so a mention inside another command's
# arguments does not match. A launcher that runs its arguments keeps the position.
# The last _SEP branch is a cmd loop body: `for /f ... in (...) do <command>`.
_SEP='(^|[;&|({`]|\$\(|\)[[:space:]]*do[[:space:]])'
_W_SUDO='(sudo|doas)([[:space:]]+-[ugC][[:space:]]+[^[:space:];&|]+|[[:space:]]+-[^[:space:];&|]*)*'
_W_TIME='timeout([[:space:]]+-[^[:space:];&|]*)*[[:space:]]+[0-9]+[smhd]?'
_W_WORD='(nohup|command|builtin|exec|time|env|then|do|else|if|while|until|setsid|!)([[:space:]]+-[^[:space:];&|]*)*'
_W_NICE='nice([[:space:]]+-n[[:space:]]+-?[0-9]+|[[:space:]]+-[0-9]+)?'
_W_CMD='cmd(\.exe)?([[:space:]]+/[a-z])*[[:space:]]+//?[ck]'
_W_PS='(pwsh|powershell)(\.exe)?([[:space:]]+-(noprofile|nop|noninteractive|noni|nologo|command|c)|[[:space:]]+-(executionpolicy|ep)[[:space:]]+[A-Za-z]+)*'
_W_SSH='ssh([[:space:]]+-[A-Za-z]+([[:space:]]+[^-[:space:];&|][^[:space:];&|]*)?)*[[:space:]]+[^-[:space:];&|][^[:space:];&|]*'
_W_WSL='wsl(\.exe)?([[:space:]]+-d[[:space:]]+[^[:space:];&|]+|[[:space:]]+--)*'
_W_ENV='[A-Za-z_][A-Za-z0-9_]*=[^[:space:];&|]*'
_WRAP="[[:space:]]*((${_W_SUDO}|${_W_TIME}|${_W_WORD}|${_W_NICE}|${_W_CMD}|${_W_PS}|${_W_SSH}|${_W_WSL}|${_W_ENV})[[:space:]]+)*"
_CMD="${_SEP}${_WRAP}"'([^[:space:];&|({=]*[/\\])?'
_END='([^A-Za-z0-9_-]|$)'
_NAMES='(pgrep|pidof|lsof|fuser|netstat|ss|ps|tasklist|get-nettcpconnection|get-netudpendpoint|get-process|gps|get-ciminstance|gcim|get-wmiobject|gwmi)'
_LOOKUP='(^|[^A-Za-z0-9_.$-])(pgrep|pidof|lsof|fuser|netstat|ss|ps|tasklist|get-nettcpconnection|get-netudpendpoint|get-process|gps|win32_process|getprocessesbyname)'"$_END"
_KILLERS='(kill|taskkill|stop-process|spps)(\.exe)?'
# A lookup inside $(...), backticks, or parentheses, past sudo and a path.
_INSIDE='(\$\(|`|\()[[:space:]]*\(?[[:space:]]*(sudo([[:space:]]+-[^[:space:];&|]+)*[[:space:]]+)?([^[:space:];&|()]*/)?'"$_NAMES$_END"

PATTERNS=(
  "${_CMD}(pkill|killall)(\\.exe)?${_END}:::kills by process name"
  "${_CMD}taskkill(\\.exe)?[[:space:]][^;&|]*(//?|-)(im|fi)([[:space:]:]|\$):::kills by image name or filter"
  "${_CMD}(stop-process|spps)(\\.exe)?[[:space:]][^;&|]*-(n|na|nam|name|processname)([[:space:]:]|\$):::kills by process name"
  "${_CMD}kill[[:space:]][^;&|]*-(name|processname)([[:space:]:]|\$):::kills by process name"
  "(^|[^A-Za-z0-9_-])(get-process|gps)([[:space:]][^;&|]*)?(\\|([^;]*\\|)?[[:space:]]*kill${_END}|\\|[^;]*((stop-process|spps)${_END}|\\.kill\\(|\\{[[:space:]]*kill${_END}|(%|foreach-object|foreach)[[:space:]]+(-membername[[:space:]]+)?kill${_END})):::pipes a process lookup into a kill"
  "${_LOOKUP}[^;]*\\)\\.kill\\(:::kills the result of a process lookup"
  "getprocessesbyname[^;]*\\.kill\\(:::kills processes found by name"
  "${_CMD}${_KILLERS}[[:space:]][^;&|]*${_INSIDE}:::kills a PID resolved from a name or a port"
  "${_LOOKUP}[^;]*\\|[[:space:]]*xargs([[:space:]]+-[^[:space:];&|]+([[:space:]]+([0-9]+|\\{\\}|''|\"\"))?)*[[:space:]]+(sudo[[:space:]]+)?([^[:space:];&|]*/)?(kill|taskkill)${_END}:::pipes a name or port lookup into xargs kill"
  "${_LOOKUP}[^;]*[^0-9&>]>[[:space:]]*[^&[:space:]].*${_CMD}${_KILLERS}[[:space:]][^;&|]*\\\$\\(:::kills PIDs a lookup wrote to a file"
  "${_CMD}fuser(\\.exe)?[[:space:]]([^;&|]*[[:space:]])?(-[a-z]*k[a-z]*|--kill)([[:space:]]|\$):::kills whatever holds a port or file"
  "${_CMD}((npx|pnpx|bunx|yarn([[:space:]]+dlx)?|pnpm([[:space:]]+(dlx|exec))?|bun([[:space:]]+x)?|npm[[:space:]]+exec)([[:space:]]+-[^[:space:]]*)*[[:space:]]+)?(kill-port|fkill|fkill-cli)(@[^[:space:];&|]*)?([[:space:];&|)]|\$):::kills by port or name with a helper package"
  "${_CMD}wmic(\\.exe)?[[:space:]][^;&|]*process[^;&|]*[[:space:]](delete|call[[:space:]]+terminate)${_END}:::terminates processes selected by a WMI query"
  "(invoke-cimmethod|invoke-wmimethod)[^;]*[[:space:]]terminate${_END}:::terminates processes through WMI"
  "win32_process[^;]*\\.terminate\\(:::terminates processes through WMI"
  "${_LOOKUP}.*${_CMD}${_KILLERS}[[:space:]][^;&|]*(\\\$[A-Za-z_{]|%%?[A-Za-z]):::kills a PID resolved earlier from a name or a port"
  "${_LOOKUP}.*\\|[[:space:]]*(stop-process|spps)${_END}:::pipes a looked-up process into Stop-Process"
  "${_LOOKUP}.*\\\$[A-Za-z_][A-Za-z0-9_]*\\.kill\\(:::kills a process object taken from a lookup"
)

MATCH=""
_first_match() {
  local text=$1 entry pattern
  MATCH=""
  [ -n "$text" ] || return 0
  shopt -s nocasematch
  for entry in "${PATTERNS[@]}"; do
    pattern=${entry%%:::*}
    if [[ "$text" =~ $pattern ]]; then
      MATCH=${entry##*:::}
      break
    fi
  done
  shopt -u nocasematch
}

shopt -s nocasematch
_split_bodies
_mask_quotes "${SCAN%$'\n'}"
_join "$MASKED"
shopt -u nocasematch
_first_match "$JOINED"

SHOWN=$COMMAND
if [ "${#SHOWN}" -gt 200 ]; then SHOWN="${SHOWN:0:200}..."; fi

if [ -n "$MATCH" ]; then
  if [ "$HOST_MODE" = "bypassPermissions" ]; then
    _nexus_msg "NOTE: full-access mode, so the command is allowed although it $MATCH."
    exit 0
  fi
  _nexus_msg "BLOCKED: '$(_nexus_esc "$SHOWN")' $MATCH. Terminate only a PID this session started, or one you established as this project's (rules/process/dev-server-safety.md), and name it literally. If the user wants this command, they can run it in their own terminal."
  exit 2
fi

# The note about written content is advisory, so a large body is not scanned.
if [ -n "$BODIES" ] && [ "${#BODIES}" -le 6000 ]; then
  shopt -s nocasematch
  _join "${BODIES%$'\n'}"
  shopt -u nocasematch
  _first_match "$JOINED"
  if [ -n "$MATCH" ]; then
    _nexus_msg "NOTE: written file content names a command that $MATCH. It is not run here, so the write is allowed."
  fi
fi
exit 0
