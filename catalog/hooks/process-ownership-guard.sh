#!/usr/bin/env bash
# Process Ownership Guard - PreToolUse Hook for Claude Code
# Blocks commands that terminate a process selected by name or port.
# Part of Nexus-Hub
#
# How it works:
#   Claude Code pipes JSON to stdin before each Bash or PowerShell tool call.
#   This script extracts tool_input.command and exits 2 (block) when the command
#   kills by name, kills a PID it resolved from a name or a port, or kills a
#   process group or every process. A literal PID above 1, the session's own
#   child ($! or a saved -PassThru process), and a PID read from a file are
#   allowed. The rule it backs: catalog/rules/process/dev-server-safety.md.
#
# Limitation (read this before trusting it): these are fixed patterns matched
# against the RAW command string, not an argv decomposition. A script file, a
# variable holding the command name, an alias, an encoded command, or an
# unlisted tool evades them. This hook reduces accidents and is
# defense-in-depth, NOT a boundary. See the "Limits and Honest Boundaries"
# section of
# catalog/skills/security-operations/agentic-endpoint-hardening/SKILL.md.
#
# Text that only names a command is not run: heredoc and PowerShell here-string
# bodies that write a file warn and allow, and a quoted argument with spaces is
# ignored unless a shell executes it (bash -c, powershell, cmd /c, ssh, eval,
# iex, a pipe into a shell) or it holds a command substitution.
#
# Time budget: a command is blocked as "could not be checked in time" when its
# runnable part is over 50000 characters, when quote matching passes over more
# than 1000000 characters, or when quotes and parentheses nest past a fixed
# depth. Both implementations use the same limits.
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
  # One pass over the backslashes: sed slows badly on a long escaped command.
  COMMAND=$(printf '%s' "$COMMAND" | LC_ALL=C awk 'BEGIN { RS = "\\"; ORS = "" }
    NR == 1 { print; next }
    literal { print; literal = 0; next }
    $0 == "" { print "\\"; literal = 1; next }
    { c = substr($0, 1, 1); rest = substr($0, 2) }
    c == "n" { print "\n" rest; next }
    c == "t" { print "\t" rest; next }
    c == "r" { print rest; next }
    c == "\"" { print; next }
    { print "\\" $0 }')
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
_trigger_re='kill|stop-process|spps|terminate|wmic|fuser|remove-ciminstance|remove-wmiobject'
[[ "$COMMAND" =~ $_trigger_re ]] || exit 0
shopt -u nocasematch
PWSH=0
if [ "$TOOL" = "PowerShell" ]; then PWSH=1; fi

# --- Analysis ---
# The awk program prints one line: BLOCK<tab>reason, NOTE<tab>reason, or OK.
# It must not contain a single quote; \047 stands for one.
_PROGRAM='
function init() {
  WORDS = "(pgrep|pidof|lsof|fuser|netstat|ss|ps|tasklist|get-nettcpconnection|get-netudpendpoint|get-process|gps|win32_process|getprocessesbyname|get-ciminstance|gcim|get-wmiobject|gwmi|lookup)"
  LOOKUP = "(^|[^a-z0-9_.$-])" WORDS "($|[^a-z0-9_-])"
  END_ = "($|[^a-z0-9_-])"
  SHELLS = "(bash|sh|zsh|dash|pwsh|powershell|iex|invoke-expression)"
  RUN_OPEN = "(^|[;&|(]|\\$\\()[ \t]*(sudo([ \t]+-[a-z]+([ \t]+[^- \t;&|<]+)?)*[ \t]+)?([^ \t;&|\"\047]*/)?(bash|sh|zsh|dash|pwsh|powershell|ssh|iex|invoke-expression)(\\.exe)?($|[ \t\"\047<])"
  RUN_AFTER = "[|][ \t]*" SHELLS
  RUN_PIPE = "^[^\"\047]*[|][ \t]*(sudo[ \t]+)?" SHELLS "($|[ \t])"
  RUN_BEFORE = "(((^|[^a-z0-9_.-])(bash|sh|zsh|dash)(\\.exe)?([ \t]+(-o[ \t]+[a-z]+|-[a-z]+|--[a-z-]+))*[ \t]+-[a-z]*c)|((^|[^a-z0-9_.-])(pwsh|powershell)(\\.exe)?([ \t]+-[a-z]+([ \t]+[a-z]+)?)*)|(cmd(\\.exe)?([ \t]+/[a-z])*[ \t]+//?[ck])|(for[ \t]+/f[^;&|]*[ \t]in[ \t]*\\()|((^|[^a-z0-9_-])(eval|iex|invoke-expression)([ \t]+-command)?)|((^|[;&| \t])ssh([ \t]+[^ \t;&|]+)+)|((bash|sh|zsh)([ \t]+-[a-z]+)*[ \t]*<<<)|(scriptblock\\]::create\\()|((^|[^a-z0-9_.-])su([ \t]+[^ \t;&|]+)*[ \t]+-c)|((^|[^a-z0-9_.-])trap([ \t]+--)?)|((^|[^a-z0-9_.-])watch([ \t]+(-n[ \t]*[0-9.]+|-[a-z-]+))*)|((^|[^a-z0-9_.-])script([ \t]+-[a-z]+)*[ \t]+-[a-z]*c)|((^|[^a-z0-9_.-])flock([ \t]+[^ \t;&|]+)+[ \t]+-c))[ \t]*$"
  W_SUDO = "(sudo|doas)([ \t]+-[ugc][ \t]+[^ \t;&|]+|[ \t]+-[^ \t;&|]*)*"
  W_TIME = "timeout([ \t]+-[^ \t;&|]*)*[ \t]+[0-9]+[smhd]?"
  W_WORD = "(nohup|command|builtin|exec|time|env|then|do|else|if|while|until|setsid|busybox|stdbuf|parallel|eval|iex|!)([ \t]+-[^ \t;&|]*)*"
  W_NICE = "nice([ \t]+-n[ \t]+-?[0-9]+|[ \t]+-[0-9]+)?"
  W_CMD = "cmd(\\.exe)?([ \t]+/[a-z])*[ \t]+//?[ck]"
  W_PS = "(pwsh|powershell)(\\.exe)?([ \t]+-(noprofile|nop|noninteractive|noni|nologo|command|c)|[ \t]+-(executionpolicy|ep)[ \t]+[a-z]+)*"
  W_SSH = "ssh([ \t]+-[a-z]+([ \t]+[^- \t;&|][^ \t;&|]*)?)*[ \t]+[^- \t;&|][^ \t;&|]*"
  W_WSL = "wsl(\\.exe)?([ \t]+-d[ \t]+[^ \t;&|]+|[ \t]+(-e|--exec|--))*"
  W_ENVCMD = "env([ \t]+(-u[ \t]+[^ \t;&|]+|-[^ \t;&|]*|[a-z_][a-z0-9_]*=[^ \t;&|]*))*"
  W_START = "(start-process([ \t]+-filepath)?|start([ \t]+\"\"|[ \t]+/[a-z]+)*)"
  W_ENV = "[a-z_][a-z0-9_]*=[^ \t;&|]*"
  W_WATCH = "watch([ \t]+(-n[ \t]*[0-9.]+|-[^ \t;&|]*))*"
  WRAP = "[ \t]*((" W_SUDO "|" W_TIME "|" W_WORD "|" W_NICE "|" W_CMD "|" W_PS "|" W_SSH "|" W_WSL "|" W_START "|" W_ENV "|" W_WATCH "|" W_ENVCMD ")[ \t]+)*"
  SEP = "(^|[;&|({`]|\\$\\(|\\)[ \t]*do[ \t]|[ \t]-exec(dir)?[ \t])"
  CMD = SEP WRAP "([^ \t;&|({=`]*[/\\\\])?"
  KILLERS = "(kill|taskkill|stop-process|spps)(\\.exe)?"
  XOPTS = "([ \t]+(-i[ \t]+[^ \t;&|]+|-[^ \t;&|]+([ \t]+([0-9]+|\\{\\}|\047\047|\"\"))?))*[ \t]+(sudo[ \t]+)?([^ \t;&|]*/)?"
  WRITER = "(>>?[ \t]*|[|][ \t]*tee([ \t]+-a)?[ \t]+|(set-content|add-content|out-file)([ \t]+-(path|filepath|literalpath))?[ \t]+)[^- \t;&|<>()][^ \t;&|<>()]*"
  WORK_LIMIT = 1000000
  N = 0
  rule(CMD "(pkill|killall)(\\.exe)?" END_, "kills by process name")
  rule(CMD "taskkill(\\.exe)?[ \t,][^;&|]*[ \t,](//?|-)(im|fi)($|[ \t:,])", "kills by image name or filter")
  rule(CMD "taskkill(\\.exe)?[ \t,]+(//?|-)(im|fi)($|[ \t:,])", "kills by image name or filter")
  rule(CMD "(stop-process|spps)(\\.exe)?[ \t][^;&|]*-(n|na|nam|name|processname)($|[ \t:])", "kills by process name")
  rule(CMD "kill[ \t][^;&|]*-(name|processname)($|[ \t:])", "kills by process name")
  if (PWSH) rule(CMD "kill[ \t][^;&|]*-(n|na|nam)($|[ \t:])", "kills by process name")
  rule(CMD "kill([ \t]+(-s[ \t]+[a-z0-9]+|-n[ \t]+[0-9]+|-[a-z0-9]+|--))+[ \t]+(-[0-9]+|0|1)($|[ \t;&|)])", "kills a process group or every process")
  rule(CMD "kill[ \t]+(0|1)($|[ \t;&|)])", "kills a process group or every process")
  rule("(^|[^a-z0-9_-])(get-process|gps)([ \t][^;&|]*)?([|]([^;]*[|])?[ \t]*kill" END_ "|[|][^;]*((stop-process|spps)" END_ "|\\.kill\\(|\\.foreach\\([ \t]*kill|[{][ \t]*kill" END_ "|(%|foreach-object|foreach)[ \t]+(-membername[ \t]+)?kill" END_ "))", "pipes a process lookup into a kill")
  rule("\\(lookup\\)[^;]*\\.(kill\\(|foreach\\([ \t]*kill)", "kills the result of a process lookup")
  rule("(^|[^a-z0-9_-])(get-process|gps)[^;]*\\.foreach\\([ \t]*kill", "kills the result of a process lookup")
  rule("getprocessesbyname[^;]*\\.kill\\(", "kills processes found by name")
  rule(CMD KILLERS "[ \t][^;&|]*(\\(lookup\\)|lookuppid)", "kills a PID resolved from a name or a port")
  rule("lookuppid[a-z.]*\\.(kill\\(|foreach\\([ \t]*kill)", "kills a process object taken from a lookup")
  rule("(^|[^a-z0-9_.-])(" WORDS "|lookuppid)([^a-z0-9_;-][^;]*)?[|][ \t]*(stop-process|spps)" END_, "pipes a looked-up process into Stop-Process")
  rule(LOOKUP "[^;]*[|][ \t]*xargs" XOPTS "(kill|taskkill)" END_, "pipes a name or port lookup into xargs kill")
  rule("xargs" XOPTS "(kill|taskkill)[^;]*<[ \t]*\\(lookup\\)", "feeds a name or port lookup to xargs kill")
  rule("(^|[^a-z0-9_-])xargs" XOPTS "(pkill|killall)" END_, "kills by process name through xargs")
  rule(CMD "fuser(\\.exe)?[ \t]([^;&|]*[ \t])?(-[a-z]*k[a-z]*|--kill)($|[ \t])", "kills whatever holds a port or file")
  rule(CMD "((npx|pnpx|bunx|yarn([ \t]+dlx)?|pnpm([ \t]+(dlx|exec))?|bun([ \t]+x)?|npm[ \t]+exec)([ \t]+-[^ \t]*)*[ \t]+)?(kill-port|fkill|fkill-cli)(@[^ \t;&|]*)?($|[ \t;&|)])", "kills by port or name with a helper package")
  rule(CMD "wmic(\\.exe)?[ \t][^;&|]*process[^;&|]*[ \t](delete|call[ \t]+terminate)" END_, "terminates processes selected by a WMI query")
  rule("(invoke-cimmethod|invoke-wmimethod)[^;]*[ \t]terminate" END_, "terminates processes through WMI")
  rule("win32_process[^;]*\\.terminate\\(", "terminates processes through WMI")
  rule("(win32_process|\\(lookup\\))[^;]*[|][^;]*(remove-ciminstance|remove-wmiobject)", "terminates processes through WMI")
  rule(CMD KILLERS "[ \t][^;&|]*\\$[{\"a-z_].*[ \t]done[ \t]*<[ \t<$\"]*\\(lookup\\)", "kills a PID resolved from a name or a port")
  # No trailing boundary after the lookup word: it could consume the ) before `do`.
  rule("(^|[^a-z0-9_.$-])" WORDS ".*" CMD KILLERS "[ \t][^;&|]*(\\$_|%%?[a-z])", "kills a PID resolved earlier from a name or a port")
}
function rule(re, why) { N++; RE[N] = re; WHY[N] = why }

# --- Heredoc and here-string bodies ---
# SCAN holds what a shell would run; BODIES holds written file content. A body
# fed to a shell stays in SCAN, and so does an opener whose terminator never
# appears.
function split_bodies(cmd,   n, L, i, line, t, body, delim, keep, pending, openers) {
  SCAN = ""; BODIES = ""; STATE = ""
  openers = (cmd ~ /<<|@["\047]/)
  n = split(cmd, L, "\n")
  for (i = 1; i <= n; i++) {
    line = L[i]
    if (body != "") {
      t = line; sub(/^[ \t]+/, "", t)
      if (body == "heredoc" && t == delim) {
        if (keep) SCAN = SCAN pending; else BODIES = BODIES pending
        pending = ""; body = ""; continue
      }
      if (body == "herestring" && substr(t, 1, 2) == delim) {
        if (keep || tolower(substr(t, 3)) ~ RUN_AFTER) SCAN = SCAN pending; else BODIES = BODIES pending
        pending = ""; body = ""
        SCAN = SCAN substr(t, 3) "\n"
        continue
      }
      pending = pending line "\n"
      continue
    }
    SCAN = SCAN line "\n"
    keep = (tolower(line) ~ RUN_OPEN)
    if (!openers) continue
    opener(line)
    if (OPEN_KIND != "") { body = OPEN_KIND; delim = OPEN_DELIM }
  }
  SCAN = SCAN pending
  sub(/\n+$/, "", SCAN)
}

# A heredoc or here-string opens only in code, not inside a quoted string or a
# comment. The quote state carries from line to line.
function opener(line,   n, i, c, top, before, m) {
  OPEN_KIND = ""
  n = length(line)
  for (i = 1; i <= n; i++) {
    c = substr(line, i, 1)
    top = substr(STATE, length(STATE), 1)
    if (top == "\047") { if (c == "\047") drop_state(); continue }
    if ((c == "\\" && !PWSH) || (c == "`" && PWSH)) { i++; continue }
    if (top == "\"") {
      if (c == "\"") drop_state()
      else if (c == "$" && substr(line, i + 1, 1) == "(") { STATE = STATE "("; i++ }
      continue
    }
    before = i > 1 ? substr(line, i - 1, 1) : ""
    if (c == "#" && (before == "" || before ~ /[ \t;]/)) return
    if (c == "\047" || c == "\"") {
      if (before == "@" && substr(line, i + 1) ~ /^[ \t]*$/) { OPEN_KIND = "herestring"; OPEN_DELIM = c "@"; return }
      STATE = STATE c
    } else if (c == "(") STATE = STATE "("
    else if (c == ")" && top == "(") drop_state()
    else if (c == "<" && before != "<" && substr(line, i + 1, 1) == "<" && substr(line, i + 2, 1) != "<") {
      m = substr(line, i, 200)
      if (match(m, /^<<-?[ \t]*["\047]?[A-Za-z_][A-Za-z0-9_.-]*["\047]?/)) {
        m = substr(m, 1, RLENGTH)
        i += RLENGTH - 1
        sub(/^<<-?[ \t]*["\047]?/, "", m)
        sub(/["\047]$/, "", m)
        OPEN_KIND = "heredoc"; OPEN_DELIM = m
      }
    }
  }
}
function drop_state() { STATE = substr(STATE, 1, length(STATE) - 1) }

# --- Quoted text and comments ---
function next_char(s, ch, i,   n) {
  n = length(s)
  for (; i <= n; i++) if (substr(s, i, 1) == ch) return i
  return 0
}
# Position of the quote that closes a double-quoted string opened before i.
function close_dq(s, i,   n, c) {
  n = length(s)
  for (; i <= n; i++) {
    if (++WORK > WORK_LIMIT) { OVER = 1; return 0 }
    c = substr(s, i, 1)
    if (c == "\\" && !PWSH) { i++; continue }
    if (c == "`" && PWSH) { i++; continue }
    if (c == "$" && substr(s, i + 1, 1) == "(") {
      i = close_paren(s, i + 1)
      if (!i) return 0
      continue
    }
    if (c == "\"") return i
  }
  return 0
}
# Position of the parenthesis that closes the one at i, past quoted text.
function close_paren(s, i,   end) {
  if (NEST >= 40) { OVER = 1; return 0 }
  NEST++
  end = paren_end(s, i)
  NEST--
  return end
}
function paren_end(s, i,   n, c, depth) {
  n = length(s)
  for (; i <= n; i++) {
    if (++WORK > WORK_LIMIT) { OVER = 1; return 0 }
    c = substr(s, i, 1)
    if (c == "\\" && !PWSH) { i++; continue }
    if (c == "\047") { i = next_char(s, "\047", i + 1); if (!i) return 0; continue }
    if (c == "\"") { i = close_dq(s, i + 1); if (!i) return 0; continue }
    if (c == "(") depth++
    else if (c == ")") { depth--; if (!depth) return i }
  }
  return 0
}
# The command substitutions inside a double-quoted string, which still run.
function substitutions(s, level,   n, i, c, e, out) {
  n = length(s)
  for (i = 1; i <= n; i++) {
    c = substr(s, i, 1)
    if (c == "\\" && !PWSH) { i++; continue }
    if (c == "`") {
      if (PWSH) { i++; continue }
      e = next_char(s, "`", i + 1)
      if (e) { out = out "`" mask(substr(s, i + 1, e - i - 1), level + 1) "` "; i = e }
      continue
    }
    if (c == "$" && substr(s, i + 1, 1) == "(") {
      e = close_paren(s, i + 1)
      if (!e) return out " " substr(s, i)
      out = out "$(" mask(substr(s, i + 2, e - i - 2), level + 1) ") "; i = e
    }
  }
  return out
}
# What a quoted string contributes: its commands when a shell runs it, itself
# when it is one word, else only its substitutions.
function quoted(content, q, before, after, level,   tail, plain, subs) {
  tail = length(before) > 400 ? substr(before, length(before) - 399) : before
  tail = tolower(tail)
  if (tail ~ /start-process([ \t]+-filepath)?[ \t]+(pwsh|powershell|cmd|bash|sh|wsl)(\.exe)?([ \t][^;|]*)?$/) {
    plain = tolower(content)
    sub(/^([ \t]*(-noprofile|-nop|-noninteractive|-noni|-nologo|-command|-c|\/c|\/k)([ \t]+|$))+/, "", plain)
    if (plain !~ /[ \t]/) return " " plain " "
    return " ; " mask(plain, level + 1) " ; "
  }
  if (tail ~ RUN_BEFORE || tolower(after) ~ RUN_PIPE) {
    plain = content
    if (q == "\"") { if (PWSH) gsub(/`/, "", plain); else gsub(/\\"/, "\"", plain) }
    return " ; " mask(plain, level + 1) " ; "
  }
  if (tail ~ /start-process[^;|]*$/) return " " content " "
  if (content != "" && content !~ /[ \t\n"\047()|;&<>`#]/) return content
  if (q == "\"") { subs = substitutions(content, level); return subs == "" ? "\"\"" : subs }
  return "\047\047"
}
function mask(s, level,   n, i, c, nx, e, out, seg, last) {
  if (level > 6) return s
  n = length(s)
  last = ""
  for (i = 1; i <= n; i++) {
    c = substr(s, i, 1)
    if (c == "\\" && !PWSH) {
      nx = substr(s, i + 1, 1)
      # An escaped separator is literal text, not a new command.
      if (nx != "" && index("|;&`", nx)) out = out "_"
      else out = out c nx
      last = nx; i++
      continue
    }
    # A PowerShell backtick escapes one character: it never opens a quote or a command.
    if (c == "`" && PWSH) {
      nx = substr(s, i + 1, 1)
      if (nx != "\n") { out = out (index("|;&`\"\047(){}", nx) ? "_" : nx); last = "_"; i++; continue }
    }
    if (c == "#" && (last == "" || last ~ /[ \t\n;]/)) {
      while (i < n && substr(s, i + 1, 1) != "\n") i++
      continue
    }
    if (c == "\047" || c == "\"") {
      e = (c == "\047") ? next_char(s, c, i + 1) : close_dq(s, i + 1)
      if (!e) return out substr(s, i)
      seg = substr(s, e + 1, 200)
      sub(/[;\n].*/, "", seg)
      out = out quoted(substr(s, i + 1, e - i - 1), c, out, seg, level)
      last = c; i = e
      continue
    }
    out = out c
    last = c
  }
  return out
}

# --- One line of ;-separated segments, in lower case ---
function join_lines(s,   n, L, i, out) {
  gsub(/\\\n/, " ", s)
  gsub(/`\n/, " ", s)
  n = split(s, L, "\n")
  for (i = 1; i <= n; i++) {
    if (L[i] ~ /([|]|&&)[ \t]*$/) out = out L[i] " "
    else out = out L[i] " ; "
  }
  sub(/ ; $/, "", out)
  out = tolower(out)
  # Discarding output writes nothing that a later command could read.
  gsub(/[0-9&]?>>?[ \t]*\/dev\/null/, " ", out)
  gsub(/[0-9&]?>>?[ \t]*\$null/, " ", out)
  gsub(/[0-9]>&[0-9]/, " ", out)
  gsub(/>&[0-9]/, " ", out)
  # A separator is its own word however the line is written.
  gsub(/;|&&|[|][|]/, " & ", out)
  return out
}

# Replace each match of re, keeping a leading separator the match consumed.
function replace_word(s, re, repl,   out, head) {
  while (match(s, re)) {
    head = substr(s, RSTART, 1)
    out = out substr(s, 1, RSTART - 1) (head ~ /[a-z]/ ? "" : head) repl
    s = substr(s, RSTART + RLENGTH)
  }
  return out s
}

# Parentheses and backticks that hold a lookup collapse to (lookup).
function mark_lookups(s,   n, i, c, e, d, buf, inner) {
  n = length(s); d = 0; buf[0] = ""
  for (i = 1; i <= n; i++) {
    c = substr(s, i, 1)
    if (c == "(") { if (d >= 100) { OVER = 1; return s } d++; buf[d] = ""; continue }
    if (c == ")" && d > 0) {
      inner = buf[d]; d--
      buf[d] = buf[d] (inner ~ LOOKUP && inner !~ /^[ \t]*(cat|get-content|gc)[ \t][^|<;]*$/ ? "(lookup)" : "(" inner ")")
      continue
    }
    if (c == "`" && !PWSH) {
      e = next_char(s, "`", i + 1)
      if (e) {
        inner = substr(s, i + 1, e - i - 1)
        buf[d] = buf[d] (inner ~ LOOKUP ? "(lookup)" : "`" inner "`")
        i = e
        continue
      }
    }
    buf[d] = buf[d] c
  }
  while (d > 0) { buf[d - 1] = buf[d - 1] "(" buf[d]; d-- }
  return buf[0]
}

# --- Variables: only the latest assignment counts ---
# own = the session child; taint = taken from a lookup.
function uses(part,   out, tok, name) {
  while (match(part, /\$[{]?[a-z_][a-z0-9_]*(\[[@*0-9]*\])?[}]?/)) {
    tok = substr(part, RSTART, RLENGTH)
    name = tok
    sub(/^\$[{]?/, "", name)
    sub(/[^a-z0-9_].*$/, "", name)
    out = out substr(part, 1, RSTART - 1)
    if (KIND[name] == "own") out = out "ownpid"
    else if (KIND[name] == "taint") out = out "lookuppid"
    else out = out tok
    part = substr(part, RSTART + RLENGTH)
  }
  return out part
}
# A copy of a variable carries what that variable holds.
function assign(name, rhs,   value, words) {
  value = uses(rhs)
  words = value
  gsub(/\((cat|get-content|gc)[ \t][^()|<;]*\)/, "(file)", words)
  if (rhs ~ /^[ \t]*(\$!|start-process)/) KIND[name] = "own"
  else if (words ~ LOOKUP || words ~ /lookuppid/ || names_file(value)) KIND[name] = "taint"
  else if (value ~ /^[ \t]*ownpid/) KIND[name] = "own"
  else KIND[name] = "other"
}
function separator(token) { return token == ";" || token == "&&" || token == "||" }
# Files that a command with a lookup writes.
function lookup_files(s,   n, Q, i, seg, m, count) {
  split("", FILES)
  n = split(s, Q, ";")
  for (i = 1; i <= n; i++) {
    seg = Q[i]
    if (seg !~ LOOKUP) continue
    while (match(seg, WRITER)) {
      m = substr(seg, RSTART, RLENGTH)
      seg = substr(seg, RSTART + RLENGTH)
      sub(/^.*[ \t>]/, "", m)
      if (length(m) > 1) { FILES[m] = 1; if (++count > 50) { OVER = 1; return } }
    }
  }
}
# The whole name: log is not named by logs/server.pid.
function has_name(text, f,   p, before, after) {
  while ((p = index(text, f))) {
    before = p > 1 ? substr(text, p - 1, 1) : ""
    after = substr(text, p + length(f), 1)
    if (before !~ /[a-z0-9_-]/ && after !~ /[a-z0-9_.\/-]/) return 1
    text = substr(text, p + 1)
  }
  return 0
}
function names_file(text,   f) {
  for (f in FILES) if (has_name(text, f)) return 1
  return 0
}
function rest_of_segment(P, n, k, first,   rhs) {
  rhs = first
  for (; k <= n && !separator(P[k]); k++) rhs = rhs " " P[k]
  sub(/^[ \t]+/, "", rhs)
  return rhs
}
function track(s,   n, P, i, k, part, name, out, seen, t, rhs) {
  split("", KIND)
  lookup_files(s)
  t = s
  while (match(t, /foreach[ \t]*\([ \t]*\$[a-z_][a-z0-9_]*[ \t]+in[ \t][^{;]*/)) {
    part = substr(t, RSTART, RLENGTH)
    t = substr(t, RSTART + RLENGTH)
    name = part
    sub(/^[^$]*\$/, "", name)
    sub(/[^a-z0-9_].*$/, "", name)
    sub(/^.*[ \t]in[ \t]/, "", part)
    if (part ~ LOOKUP) KIND[name] = "taint"
  }
  s = mark_lookups(s)
  n = split(s, P, /[ \t]+/)
  seen = 0
  for (i = 1; i <= n; i++) {
    part = P[i]
    if (separator(part)) seen = 0
    if (part ~ LOOKUP) seen = 1
    if (match(part, /^[({]*\$?[a-z_][a-z0-9_]*[+]?=/)) {
      name = substr(part, 1, RLENGTH)
      rhs = substr(part, RLENGTH + 1)
      gsub(/[^a-z0-9_]/, "", name)
      assign(name, rest_of_segment(P, n, i + 1, rhs))
    } else if (part ~ /^\$[a-z_][a-z0-9_]*$/ && P[i + 1] ~ /^=($|[^=])/) {
      name = substr(part, 2)
      assign(name, rest_of_segment(P, n, i + 2, substr(P[i + 1], 2)))
      out = out " " part
      continue
    } else if (part == "for" && P[i + 2] == "in") {
      assign(P[i + 1], rest_of_segment(P, n, i + 3, ""))
    } else if (part == "read" || part == "mapfile" || part == "readarray") {
      for (k = i + 1; k <= n && P[k] ~ /^-/; k++) { }
      name = P[k]
      gsub(/[^a-z0-9_]/, "", name)
      rhs = uses(rest_of_segment(P, n, k + 1, ""))
      if (name != "" && (seen || rhs ~ LOOKUP || rhs ~ /lookuppid/ || names_file(rhs))) KIND[name] = "taint"
    }
    out = out " " uses(part)
  }
  sub(/^ /, "", out)
  return out
}

# A file a lookup wrote, named again by a kill, carries the looked-up PIDs.
function named_by_kill(seg, list,   f) {
  if (seg !~ ("(^|[^a-z0-9_-])" KILLERS "($|[^a-z0-9_-])")) return 0
  for (f in list) if (has_name(seg, f)) return 1
  return 0
}
function via_file(s,   n, Q, i, seg, m, list, count) {
  n = split(s, Q, ";")
  for (i = 1; i <= n; i++) {
    seg = Q[i]
    if (named_by_kill(seg, list)) return 1
    if (seg !~ LOOKUP) continue
    while (match(seg, WRITER)) {
      m = substr(seg, RSTART, RLENGTH)
      seg = substr(seg, RSTART + RLENGTH)
      sub(/^.*[ \t>]/, "", m)
      if (length(m) > 1) { list[m] = 1; if (++count > 50) { OVER = 1; return 0 } }
      if (named_by_kill(seg, list)) return 1
    }
  }
  return 0
}

function verdict(text, prose,   t, r, i) {
  WORK = 0; NEST = 0; OVER = 0
  # Written content is prose, where an apostrophe is not a quote.
  t = join_lines(prose ? text : mask(text, 0))
  if (PWSH) t = replace_word(t, "(^|[;&|({][ \t]*)ps[ \t]", "get-process ")
  gsub(/get-process[ \t]+-id([ \t]|:)/, "get-processbyid ", t)
  gsub(/gps[ \t]+-id([ \t]|:)/, "get-processbyid ", t)
  t = t " "
  gsub(/pkill[ \t]+(-0|-l|--help|--version)[ \t]/, "probe-check ", t)
  gsub(/killall[ \t]+(-0|-l|--help|--version)[ \t]/, "probe-check ", t)
  gsub(/kill[ \t]+(-0|-l|--help|--version)[ \t]/, "probe-check ", t)
  t = replace_word(t, "(^|[^a-z0-9_-])ps([ \t]+-o[ \t]+[^ \t;&|]+)?[ \t]+-p[ \t]+[^ \t;&|]+", "psbyid")
  t = replace_word(t, "(^|[^a-z0-9_-])(command[ \t]+-v|which|type)[ \t]+(pkill|killall|taskkill|fuser|kill)", "lookup-name")
  t = track(t)
  if (OVER) return "could not be checked in time"
  # A parent the session owns: its child, itself, a PID above 1, or a variable
  # that no lookup set.
  while (match(t, /pkill[ \t]+(-(sig)?(term|kill|hup|int|quit|usr1|usr2|[0-9]+)[ \t]+)*-p[ \t]+(ownpid|\$\$|\$!|\$[{]?[a-z_][a-z0-9_]*[}]?|[2-9]|[1-9][0-9]+)[ \t]*($|[;&|])/))
    t = substr(t, 1, RSTART - 1) "pkill-children " substr(t, RSTART + RLENGTH - 1)
  # A PID read out of a file is not a looked-up value; via_file covers the rest.
  r = t
  gsub(/\((get-content|gc|cat)[ \t][^()|]*\)/, "(file)", r)
  for (i = 1; i <= N; i++) if (r ~ RE[i]) return WHY[i]
  if (via_file(t)) return "kills PIDs a lookup wrote to a file"
  return OVER ? "could not be checked in time" : ""
}
# Length in characters, not bytes: the PowerShell sibling counts the same.
function characters(s,   parts) { return length(s) - (split(s, parts, /[\200-\277]/) - 1) }

{ buffer = buffer $0 "\n" }
END {
  sub(/\n$/, "", buffer)
  PWSH = (pwsh == "1")
  init()
  split_bodies(buffer)
  if (length(SCAN) > 50000 && characters(SCAN) > 50000) { print "BLOCK\tcould not be checked in time"; exit }
  why = verdict(SCAN, 0)
  if (why != "") { print "BLOCK\t" why; exit }
  if (BODIES != "" && length(BODIES) <= 6000) {
    sub(/\n$/, "", BODIES)
    why = verdict(BODIES, 1)
    if (why != "") { print "NOTE\t" why; exit }
  }
  print "OK"
}
'
RESULT=$(printf '%s\n' "$COMMAND" | LC_ALL=C awk -v pwsh="$PWSH" "$_PROGRAM" 2>/dev/null) || RESULT=""
RESULT=${RESULT//$'\r'/}
# No answer from the analyzer is not an allow.
if [ -z "$RESULT" ]; then RESULT=$'BLOCK\tcould not be checked in time'; fi
KIND=${RESULT%%$'\t'*}
MATCH=${RESULT#*$'\t'}

SHOWN=$COMMAND
if [ "${#SHOWN}" -gt 200 ]; then SHOWN="${SHOWN:0:200}..."; fi

if [ "$KIND" = "BLOCK" ]; then
  if [ "$HOST_MODE" = "bypassPermissions" ]; then
    _nexus_msg "NOTE: full-access mode, so the command is allowed although it $MATCH."
    exit 0
  fi
  _nexus_msg "BLOCKED: '$(_nexus_esc "$SHOWN")' $MATCH. Terminate only a PID this session started, or one you established as this project's (rules/process/dev-server-safety.md), and name it literally. If the user wants this command, they can run it in their own terminal."
  exit 2
fi
if [ "$KIND" = "NOTE" ]; then
  _nexus_msg "NOTE: written file content names a command that $MATCH. It is not run here, so the write is allowed."
fi
exit 0
