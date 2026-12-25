#!/usr/bin/env bash
# Git Guardrails - PreToolUse Hook for Claude Code
# Blocks dangerous git commands before execution.
# Part of Nexus-Hub
#
# How it works:
#   Claude Code pipes JSON to stdin before each Bash tool call.
#   This script extracts the command, checks it against dangerous
#   patterns, and exits 2 (block) or 0 (allow).
#
# To customize: edit the DANGEROUS_PATTERNS array below.
# Format: "regex_pattern:::Human-readable description"
#
# Limitation (read this before trusting it): these are fixed regexes matched
# against the RAW command string, not an argv decomposition. Quoting, unusual
# spacing, environment indirection, and equivalent alternate flags can all evade
# them, and a flag nobody listed will pass silently. This hook is
# defense-in-depth, NOT a boundary. See the "Limits and Honest Boundaries"
# section of catalog/skills/security-operations/agentic-endpoint-hardening/SKILL.md.
#
# Opt-in bypass-flag mode (v4.14.4): when ~/.nexus-hub/guardrails.json sets
# "block_git_bypass_flags": true (or NEXUS_GUARD_GIT_BYPASS=1), the flags that skip
# git hooks or commit signing are blocked as well: --no-verify, git commit -n, and
# --no-gpg-sign, plus gpgsign=false set inline or persisted. It is off by default and
# the switch file is read on every run, so it needs no restart. This mode is
# defense-in-depth, NOT a boundary. Its limits: environment-variable skips (HUSKY=0,
# SKIP=, LEFTHOOK=0, GIT_CONFIG_*), git plumbing (commit-tree, update-ref), shell
# aliases and scripts, and an agent that edits guardrails.json
# itself. The full list is on the mode's block below and in
# docs/decisions/*/tooling/2026-10-14-opt-in-git-bypass-flag-guard.md.
#
# This hook runs for the Bash tool and the PowerShell tool (settings.json matcher
# "Bash|PowerShell"); both send the command as tool_input.command.

set -euo pipefail

# Read Settings on every invocation. Only JSON false disables this protection.
_nexus_guardrail_disabled() {
  local guard_home="${HOME:-${USERPROFILE:-}}" guard_file
  [ -n "$guard_home" ] || return 1
  guard_file="$guard_home/.nexus-hub/guardrails.json"
  [ -f "$guard_file" ] || return 1
  if command -v jq >/dev/null 2>&1; then
    jq -e -s --arg key "$1" 'length == 1 and (.[0] | type) == "object" and .[0][$key] == false' "$guard_file" >/dev/null 2>&1
    return $?
  fi
  local guard_py guard_verdict
  for guard_py in python3 python; do
    command -v "$guard_py" >/dev/null 2>&1 || continue
    guard_verdict=$("$guard_py" -c 'import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as stream:
        config = json.load(stream)
    print("disabled" if isinstance(config, dict) and config.get(sys.argv[2]) is False else "enabled")
except (OSError, ValueError, TypeError):
    print("enabled")' "$guard_file" "$1" 2>/dev/null) || continue
    guard_verdict=${guard_verdict//$'\r'/}
    if [ "$guard_verdict" = "disabled" ]; then return 0; fi
    if [ "$guard_verdict" = "enabled" ]; then return 1; fi
  done
  return 1
}

# Nexus-Hub source label; echoed values cannot forge a new tagged line.
readonly _NEXUS_TAG="[Nexus-Hub: git-guardrails]"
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

# --- Shared git global-option prefix (v4.15.29) ---
# git accepts global options between `git` and the subcommand (`git -C <path> clean
# -fdX`). GIT_PRE reads the documented ones exactly, including a quoted value that
# holds a separator. GIT_ANY is the per-segment net: `git`, then anything up to a
# `;`, `&`, `|` or the end of the line, then the subcommand, so an option GIT_PRE
# does not name is still caught. The net also matches quoted text such as
# `git log --grep "reset --hard"`; that accepted false block is cleared by one
# Approve. The bypass-flag reader below uses the same GIT_GOPT and GIT_VAL.
# A bare value may not start with a quote, so it never overlaps a quoted one.
readonly GIT_VAL=$'("[^"]*"|\'[^\']*\'|[^[:space:]"\'][^[:space:]]*)'
readonly GIT_GOPT="(-C[[:space:]]+$GIT_VAL|-c[[:space:]]+$GIT_VAL|--(git-dir|work-tree|namespace|super-prefix|config-env)(=|[[:space:]]+)$GIT_VAL|--exec-path(=[^[:space:]]+)?|--(no-pager|paginate|bare|no-replace-objects|literal-pathspecs|glob-pathspecs|noglob-pathspecs|icase-pathspecs|no-optional-locks|no-lazy-fetch|html-path|man-path|info-path)|-p|-P)"
readonly GIT_PRE="git(\\.exe)?[\"']?([[:space:]]+$GIT_GOPT)*"
readonly GIT_ANY="git(\\.exe)?[\"']?[^;&|]*[[:space:]]"
G="(${GIT_PRE}[[:space:]]+|${GIT_ANY})[\"']?"  # a destructive rule's git part; a quoted subcommand still counts
Q="[\"']?"                                 # the closing quote of a quoted subcommand
R='([[:space:]][^;&|]*)?[[:space:]]'      # other words of the same segment

# --- Dangerous patterns ---
# Each line: "extended_regex:::description"
DANGEROUS_PATTERNS=(
  "${G}push${Q}${R}--force:::Force push overwrites remote history"
  "${G}push${Q}${R}-[a-zA-Z]*f:::Force push overwrites remote history"
  "${G}push${Q}${R}\\+[^[:space:]]:::Force push (a +refspec) overwrites remote history"
  "${G}push${Q}${R}--force-with-lease:::Force-with-lease push overwrites remote history"
  "${G}reset${Q}${R}--hard:::Hard reset discards all uncommitted work"
  "${G}clean${Q}${R}(-[a-zA-Z]*f|--force):::Clean -f permanently deletes untracked files"
  "${G}branch${Q}${R}(-[a-zA-Z]*D|--delete${R}--force|--force${R}--delete):::Force-delete branch without merge check"
  "${G}checkout${Q}[[:space:]]+\\.:::Discards all working tree changes"
  "${G}checkout${Q}[[:space:]]+--[[:space:]]+\\.:::Discards all working tree changes"
  "${G}restore${Q}[[:space:]]+\\.:::Discards all working tree changes"
  "${G}stash${Q}[[:space:]]+drop:::Permanently loses stashed work"
  "${G}stash${Q}[[:space:]]+clear:::Permanently loses all stashed work"
  'rm\s+-[a-zA-Z]*(r[a-zA-Z]*f|f[a-zA-Z]*r)[a-zA-Z]*\s+\.git:::Destroys the entire repository'
  # Execution indirection via git metadata (group B of the canonical
  # execution-trigger surface list). Both settings name something git EXECUTES on
  # ordinary operations, so writing either turns a routine git command into
  # arbitrary code execution. GIT_PRE tolerates other global options (another -c,
  # -C <path>) appearing first, so interleaving them is not an evasion. These two
  # are never approvable once, so they take the exact prefix and not the net.
  "${GIT_PRE}[[:space:]]+-c[[:space:]]*core\\.hooksPath[[:space:]]*=:::Redirects git hooks to an agent-chosen directory, so a later git operation executes it"
  "${GIT_PRE}[[:space:]]+-c[[:space:]]*core\\.fsmonitor[[:space:]]*=:::Sets the filesystem-monitor command git runs on ordinary operations, which is arbitrary execution"
)

# --- Read JSON from stdin ---
INPUT=$(cat)
# Nexus Settings guard switches apply in every host permission mode.
# Extract the command from tool_input.command
# The `|| true` on both branches is load-bearing under `set -euo pipefail`: a
# grep that matches nothing, or jq on a malformed payload, returns non-zero, and a
# failing command substitution in an assignment ABORTS the script with exit 1
# instead of reaching the allow path below. Without it this hook exited 1 on any
# payload carrying no command (empty, malformed, or a non-Bash tool call).
if command -v jq >/dev/null 2>&1; then
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
else
  # Fallback: basic JSON extraction via grep/sed
  COMMAND=$(echo "$INPUT" | LC_ALL=C grep -oE '"command"[[:space:]]*:[[:space:]]*"([^"\\]|\\.)*"' | head -1 | sed 's/.*"command"[[:space:]]*:[[:space:]]*"//;s/"$//' || true)
  # Un-escape the JSON string escapes this path leaves behind. Without this the
  # extracted command is a SINGLE line carrying a literal backslash-n, which is
  # not what the user is about to run, so any line-oriented analysis below (the
  # heredoc split in particular) sees one long line instead of a script. The .ps1
  # sibling needs no equivalent step because ConvertFrom-Json already decodes
  # these; this is the cost of not having jq, not a second policy.
  #
  # An escaped backslash is parked on \x01 first, so a literal backslash sitting
  # before an n is never turned into a newline.
  COMMAND=$(printf '%s' "$COMMAND" | sed -e 's/\\\\/\x01/g' -e 's/\\n/\n/g' -e 's/\\t/\t/g' -e 's/\\"/"/g' -e 's/\\r//g' -e 's/\x01/\\/g')
fi

# Drop carriage returns however they arrived. jq on Windows can hand back CRLF
# lines, and the fallback above sees them escaped. Either way a trailing CR makes
# the closing heredoc delimiter stop matching, the body never ends, and every
# later line is swallowed unscanned - the guard fails OPEN on a destructive
# command placed after a heredoc. A CR carries no meaning in a command line.
COMMAND=${COMMAND//$(printf '\r')/}

# If we couldn't extract a command, allow (don't block non-Bash tools)
if [ -z "${COMMAND:-}" ]; then
  exit 0
fi

# --- Approve-once (v4.15.28) ---
# A blocked command from the pattern list (not the execution-indirection or bypass-flag
# blocks) can be approved by the user once: the block message shows the exact command,
# the user approves it in the next message, and the user-prompt hook writes a
# one-time grant for this session and command. The helper consumes that grant here.
# Specification: scripts/git_guard_grant.py. Without a session id, the helper or Python,
# the command simply stays blocked.
if command -v jq >/dev/null 2>&1; then
  SESSION=$(printf '%s' "$INPUT" | jq -r '(.session_id // "") | if type == "string" then . else "" end' 2>/dev/null || true)
else
  SESSION=$(printf '%s' "$INPUT" | LC_ALL=C grep -oE '"session_id"[[:space:]]*:[[:space:]]*"[^"\\]*"' | head -1 | sed 's/.*"session_id"[[:space:]]*:[[:space:]]*"//;s/"$//' || true)
fi
SESSION=${SESSION//$'\r'/}
GRANT_HINT=0
GRANT_NOTE=""
# The host's working directory identifies the repository of a branch deletion without `cd`.
# It travels as base64: of the path with jq, else of the raw JSON string, which the helper decodes.
_nexus_host_cwd() {
  local host_cwd=""
  if command -v jq >/dev/null 2>&1; then
    host_cwd=$(printf '%s' "$INPUT" | jq -r '(.cwd // "") | if type == "string" then . else "" end' 2>/dev/null || true)
  else
    host_cwd=$(printf '%s' "$INPUT" | LC_ALL=C grep -oE '"cwd"[[:space:]]*:[[:space:]]*"([^"\\]|\\.)*"' | head -1 | sed 's/^"cwd"[[:space:]]*:[[:space:]]*//' || true)
  fi
  host_cwd=${host_cwd//$'\r'/}
  printf '%s' "$host_cwd" | base64 | tr -d '\r\n'
}

_nexus_allowed_once() {
  local helper encoded cwd py rc note
  helper="${HOME:-${USERPROFILE:-}}/.nexus-hub/scripts/git_guard_grant.py"
  [ -n "${SESSION:-}" ] && [ -f "$helper" ] || return 1
  encoded=$(printf '%s' "$COMMAND" | base64 | tr -d '\r\n') || return 1
  cwd=$(_nexus_host_cwd) || cwd=""
  for py in python3 python; do
    command -v "$py" >/dev/null 2>&1 || continue
    rc=0
    note=$(printf '%s' "$encoded" | "$py" "$helper" guard --session "$SESSION" --cwd "$cwd" 2>/dev/null) || rc=$?
    case $rc in
      0) return 0 ;;
      1) GRANT_HINT=1; GRANT_NOTE=${note//$'\r'/}; return 1 ;;
      2|3) return 1 ;;
    esac  # any other code is not a working Python (the Windows Store stub): try the next one
  done
  return 1
}

# --- Heredoc-body separation ---
# A command that WRITES a file (cat > doc.md <<'EOF' ... EOF) carries the file's
# text inside the same raw string the patterns are matched against. Documentation
# that merely NAMES a destructive command then reads as an attempt to RUN one.
# This is not hypothetical: writing the comparison report that introduced this
# function was blocked by exactly that false positive.
#
# The split below is deliberate about direction. Bodies are removed from the
# BLOCKING scan, but a pattern found only inside a body still emits a warning on
# stderr rather than vanishing, so the guard never silently matches less. A body
# can of course be a script that is executed later, which this cannot see -- but
# neither can it see `echo ... > x.sh`, and the header above already states that
# this hook is defense-in-depth, not a boundary. A guard that blocks ordinary
# documentation writes gets switched off, and a switched-off guard protects
# nothing.
strip_heredoc_bodies() {
  # Held in a variable because an inline bracket expression carrying BOTH quote
  # characters cannot survive bash's own quoting rules inside [[ =~ ]].
  local hd_re='<<-?[[:space:]]*["'"'"']?([A-Za-z_][A-Za-z0-9_]*)["'"'"']?'
  local line trimmed delim="" inbody=0 out=""
  while IFS= read -r line || [ -n "$line" ]; do
    if [ "$inbody" -eq 1 ]; then
      trimmed="${line#"${line%%[![:space:]]*}"}"
      if [ "$trimmed" = "$delim" ]; then
        inbody=0
      fi
      continue
    fi
    if [[ "$line" =~ $hd_re ]]; then
      delim="${BASH_REMATCH[1]}"
      inbody=1
    fi
    out+="$line"$'
'
  done
  printf '%s' "$out"
}

# Every check below records its match here instead of exiting at once, so the
# approve-once decision at the end sees all of them (v4.15.29). A grant applies only
# when every match is approvable: one Approve for `git -c core.fsmonitor=x reset
# --hard` would otherwise also run the indirection. HIT_OK is 1 for approvable.
HIT_MSG=()
HIT_OK=()
_nexus_hit() { HIT_MSG+=("$1"); HIT_OK+=("$2"); }

# SCAN drives every block decision below; COMMAND is kept for reporting and for
# the written-content warning.
if ! _nexus_guardrail_disabled block_dangerous_git; then
SCAN=$(printf '%s' "$COMMAND" | strip_heredoc_bodies)

# --- Check command against each pattern ---
for entry in "${DANGEROUS_PATTERNS[@]}"; do
  PATTERN="${entry%%:::*}"
  DESC="${entry##*:::}"
  # git reads config keys case-insensitively, so the core.* entries must too.
  GREP_FLAGS=-qE
  case "$PATTERN" in *'core\.'*) GREP_FLAGS=-qiE ;; esac

  if echo "$SCAN" | grep "$GREP_FLAGS" "$PATTERN"; then
    # The execution-indirection entries (core.*) are never approvable once.
    OK=1
    [ "$GREP_FLAGS" = -qE ] || OK=0
    _nexus_hit "BLOCKED: '$(_nexus_esc "$COMMAND")' matches dangerous git pattern. $(_nexus_esc "$DESC"). The user has prevented you from doing this." "$OK"
  elif echo "$COMMAND" | grep "$GREP_FLAGS" "$PATTERN"; then
    _nexus_msg "NOTE: a dangerous git pattern ($(_nexus_esc "$DESC")) appears inside written file content, not as a command. Allowing the write."
  fi
done

# --- Persistent execution-indirection guard (group B, `git config` form) ---
# core.hooksPath and core.fsmonitor are reachable two ways: inline for a single
# invocation (`git -c key=value ...`, caught by the pattern list above) and
# PERSISTENTLY via `git config`, which writes the value into .git/config so it
# applies to every later operation. The persistent form needs its own check
# because a read of the same key is harmless: `git config --get core.hooksPath`
# only inspects, so matching the key alone would false-positive on a diagnostic
# command. Flag the write forms and let the read forms through.
if echo "$SCAN" | grep -qE '(^|[;&|]|[[:space:]])git([[:space:]]|$).*config' \
   && echo "$SCAN" | grep -qiE 'core\.(hooksPath|fsmonitor)' \
   && ! echo "$SCAN" | grep -qE '\-\-(get|get-all|get-regexp|get-urlmatch|list|unset|unset-all)([[:space:]]|=|$)'; then
  _nexus_hit "BLOCKED: '$(_nexus_esc "$COMMAND")' persists a git execution-indirection setting (core.hooksPath / core.fsmonitor). Git executes the named directory or command on ordinary operations, so this turns a later routine git call into arbitrary execution. The user has prevented you from doing this." 0
fi

# --- Protected-branch guard (opt-in via NEXUS_PROTECTED_BRANCHES) ---
# When a project declares protected (release-only) branches, block a direct
# `git commit` on them so feature/version work goes through a feature branch.
# Inert by default: does nothing unless NEXUS_PROTECTED_BRANCHES is set.
#   Configure : NEXUS_PROTECTED_BRANCHES="main develop"   (space- or comma-separated)
#   Override  : NEXUS_PROTECTED_BRANCH_ALLOW=1            (allow one legitimate commit)
# Targets `git commit` only -- release merges (`git merge --no-ff` on the
# protected branch) and pushes are intentionally NOT blocked.
if [ -n "${NEXUS_PROTECTED_BRANCHES:-}" ] \
   && [ "${NEXUS_PROTECTED_BRANCH_ALLOW:-0}" != "1" ] \
   && echo "$SCAN" | grep -qE '(^|[;&|]|[[:space:]])git[[:space:]]+commit([[:space:]]|$)'; then
  CURRENT_BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
  if [ -n "$CURRENT_BRANCH" ]; then
    PROTECTED_LIST=$(echo "${NEXUS_PROTECTED_BRANCHES}" | tr ',' ' ')
    for b in $PROTECTED_LIST; do
      if [ "$b" = "$CURRENT_BRANCH" ]; then
        _nexus_hit "BLOCKED: direct commit to protected branch '$(_nexus_esc "${CURRENT_BRANCH}")'. Branch off the integration branch first (e.g. 'git checkout -b feat/<slug>') and commit there; the protected branch receives release merges only. To allow this one commit, set NEXUS_PROTECTED_BRANCH_ALLOW=1." 0
        break
      fi
    done
  fi
fi

fi

# --- Opt-in git bypass-flag guard (v4.14.4) ---
# Blocks the flags that skip git hooks or commit signing, when a team opts in.
# Inert by default. Specification: docs/decisions/*/tooling/2026-10-14-opt-in-git-bypass-flag-guard.md
#   Switch   : ~/.nexus-hub/guardrails.json  {"block_git_bypass_flags": true}
#              Read on EVERY run, so editing it takes effect on the next command.
#   Override : NEXUS_GUARD_GIT_BYPASS=1 (on) or =0 (off), read ONLY from this
#              hook's own environment. It is never parsed from the command text.
#   A missing file means off. A malformed file means off plus one stderr warning
#   naming the file; it never crashes the hook, which would block every command.
#
# Blocked when on: --no-verify (and prefixes from --no-v) on commit, push, merge,
# rebase, am; -n as a `git commit` option (the short-option scan stops at an
# option that takes an argument, so -mn and -uno are not -n); --no-gpg-sign (and
# prefixes from --no-g) on commit, merge, rebase, cherry-pick, revert; inline
# -c commit.gpgsign=<false-like> and persistent `git config commit.gpgsign|
# tag.gpgsign <false-like>`, key in any letter case; all of these after git
# global options (git -C repo commit -n). Not blocked: git push -n, git log -n,
# git commit --no-edit.
#
# Before matching, quoted -m/--message/-F/--file values and heredoc bodies that
# only write a file are stripped; a heredoc body fed to an interpreter (bash, sh,
# zsh, pwsh, powershell, python) is kept and scanned.
#
# Documented limits (this is defense-in-depth, NOT a boundary):
#   - environment-variable skips (HUSKY=0, SKIP=, LEFTHOOK=0, GIT_CONFIG_*)
#   - git plumbing (commit-tree, update-ref, hash-object)
#   - shell aliases, wrapper scripts, and git aliases
#   - an agent that edits guardrails.json or this hook itself
#   - a flag built at run time (variables, command substitution, eval), quoted
#     as a separate word, or handed to a program that runs git later
#   - git config --unset commit.gpgsign
#   - without jq and without a working python, a malformed guardrails.json is
#     detected best effort only (the mode still stays off)
bypass_mode_on() {
  case "${NEXUS_GUARD_GIT_BYPASS:-}" in
    1) return 0 ;;
    0) return 1 ;;
  esac
  local home_dir="${HOME:-${USERPROFILE:-}}"
  local cfg="$home_dir/.nexus-hub/guardrails.json"
  if [ -z "$home_dir" ] || [ ! -f "$cfg" ]; then return 1; fi
  local content verdict="" flat bom=$'\xEF\xBB\xBF'
  content=$(cat "$cfg" 2>/dev/null || true)
  content=${content#"$bom"}
  content=${content//$'\r'/}
  if command -v jq >/dev/null 2>&1; then
    # jq reads a stream of JSON values, so `{...} trailing` yields a verdict for the first
    # value before failing on the rest. Slurp the file as one document and treat any jq
    # failure as malformed, as the python and .ps1 parsers do.
    if verdict=$(printf '%s' "$content" | jq -rs 'if length == 1 and (.[0] | type) == "object" then (.[0].block_git_bypass_flags == true | tostring) else "invalid" end' 2>/dev/null); then
      verdict=${verdict//$'\r'/}
    else
      verdict=invalid
    fi
  else
    # No jq: let a real JSON parser validate the file, so a malformed one warns as the
    # .ps1 does. A missing interpreter, or one that is not a working Python (the Windows
    # Store python3 stub prints an install message and exits non-zero), yields no verdict
    # word, so the grep path below decides instead; it never misreports the file.
    local py_code='import json, sys
try:
    d = json.loads(sys.stdin.read())
except ValueError:
    print("invalid")
else:
    print(("true" if d.get("block_git_bypass_flags") is True else "false") if isinstance(d, dict) else "invalid")'
    local py py_out
    for py in python3 python; do
      command -v "$py" >/dev/null 2>&1 || continue
      py_out=$(printf '%s' "$content" | "$py" -c "$py_code" 2>/dev/null) || continue
      py_out=${py_out//$'\r'/}
      case "$py_out" in
        true|false|invalid) verdict=$py_out; break ;;
      esac
    done
    if [ -z "$verdict" ]; then
      flat=$(printf '%s' "$content" | tr -d '[:space:]')
      case "$flat" in
        '{'*'}')
          if printf '%s' "$flat" | grep -qE '"block_git_bypass_flags":true([,}]|$)'; then verdict=true; else verdict=false; fi ;;
        *) verdict=invalid ;;
      esac
    fi
  fi
  case "$verdict" in
    true) return 0 ;;
    false) return 1 ;;
  esac
  _nexus_msg "WARNING: git-guardrails: $(_nexus_esc "$cfg") is not a valid JSON object; the git bypass-flag guard stays off."
  return 1
}

# Like strip_heredoc_bodies, but keeps a body whose opener line names an
# interpreter, and does not mistake a here-string (<<<) for a heredoc.
bypass_strip_heredocs() {
  local hd_re='(^|[^<])<<-?[[:space:]]*["'"'"']?([A-Za-z_][A-Za-z0-9_]*)["'"'"']?'
  local interp_re='(^|[^A-Za-z0-9_.-])(bash|sh|zsh|pwsh|powershell|python[0-9.]*)(\.exe)?([^A-Za-z0-9_.-]|$)'
  local line trimmed delim="" inbody=0 keep=0 out="" nl=$'\n'
  while IFS= read -r line || [ -n "$line" ]; do
    if [ "$inbody" -eq 1 ]; then
      trimmed="${line#"${line%%[![:space:]]*}"}"
      if [ "$trimmed" = "$delim" ]; then
        inbody=0
      elif [ "$keep" -eq 1 ]; then
        out+="$line$nl"
      fi
      continue
    fi
    if [[ "$line" =~ $hd_re ]]; then
      delim="${BASH_REMATCH[2]}"
      inbody=1
      keep=0
      if [[ "$line" =~ $interp_re ]]; then keep=1; fi
    fi
    out+="$line$nl"
  done
  printf '%s' "$out"
}

# Replace each quoted -m/--message/-F/--file value (also attached to a short
# cluster such as -am "text") with "", so a message that names a flag is not one.
bypass_strip_messages() {
  local s="$1" m out=""
  local re='(^|[[:space:]])(-[a-zA-Z]*[mF]|--message|--file)[[:space:]]*=?[[:space:]]*("[^"]*"|'"'"'[^'"'"']*'"'"')'
  while [[ "$s" =~ $re ]]; do
    m="${BASH_REMATCH[0]}"
    out+="${s%%"$m"*}${BASH_REMATCH[1]}${BASH_REMATCH[2]} \"\""
    s="${s#*"$m"}"
  done
  printf '%s' "$out$s"
}

# Returns 0 and prints a short reason when $1 holds a bypass flag.
bypass_detect() {
  local text seg nl=$'\n'
  text=$(printf '%s' "$1" | bypass_strip_heredocs)
  text=$(bypass_strip_messages "$text")
  text=${text//\\$nl/ }
  text=${text//\`$nl/ }
  local q=$'["\']'
  local val="$GIT_VAL" gopt="$GIT_GOPT"
  local pre="(^|[[:space:](\`{\"'])([^[:space:]]*[/\\\\])?git(\\.exe)?$q?([[:space:]]+$gopt)*"
  local end="([[:space:]\"'=]|\$)"
  local re_nv="${pre}[[:space:]]+(commit|push|merge|rebase|am)[[:space:]]+(.*[[:space:]])?$q?--no-v(e(r(i(f(y)?)?)?)?)?$end"
  local re_n="${pre}[[:space:]]+commit[[:space:]]+(.*[[:space:]])?-[ABDEGHIJKLMNOPQRTUVWXYZabdefghijklnopqrsvwxyz]*n[^[:space:]\"']*([[:space:]\"']|\$)"
  local re_ng="${pre}[[:space:]]+(commit|merge|rebase|cherry-pick|revert)[[:space:]]+(.*[[:space:]])?$q?--no-g(p(g(-(s(i(g(n)?)?)?)?)?)?)?$end"
  local re_inline="${pre}[[:space:]]+-c[[:space:]]*$q?(commit|tag)\\.gpgsign[[:space:]]*=[[:space:]]*$q?(false|no|off|0)?$q?([[:space:]]|\$)"
  local re_cfg="${pre}[[:space:]]+config(([[:space:]]+(--file|-f|--blob)[[:space:]]+$val)|([[:space:]]+-{1,2}[A-Za-z][A-Za-z-]*(=[^[:space:]]+)?))*[[:space:]]+$q?(commit|tag)\\.gpgsign$q?[[:space:]]+($q?(false|no|off|0)$q?|\"\"|'')([[:space:]]|\$)"
  local segments
  # shellcheck disable=SC2020
  segments=$(printf '%s' "$text" | tr ';|&' '\n\n\n')  # three separators, each mapped to a newline
  while IFS= read -r seg; do
    case "$seg" in *git*) ;; *) continue ;; esac
    if grep -qE "$re_nv" <<<"$seg"; then echo "--no-verify skips git hooks"; return 0; fi
    if grep -qE "$re_n" <<<"$seg"; then echo "-n skips git hooks"; return 0; fi
    if grep -qE "$re_ng" <<<"$seg"; then echo "--no-gpg-sign skips commit signing"; return 0; fi
    if grep -qEi "$re_inline" <<<"$seg"; then echo "an inline gpgsign=false setting skips commit signing"; return 0; fi
    if grep -qEi "$re_cfg" <<<"$seg"; then echo "persisting gpgsign=false skips commit signing"; return 0; fi
  done <<<"$segments"
  return 1
}

# The pre-filter keeps the switch file unread (and a malformed-file warning
# unprinted) for commands that do not mention git at all.
case "$COMMAND" in
  *git*)
    if bypass_mode_on; then
      if BYPASS_REASON=$(bypass_detect "$COMMAND"); then
        _nexus_hit "BLOCKED: '$(_nexus_esc "$COMMAND")' skips git hooks or commit signing ($(_nexus_esc "$BYPASS_REASON")). The opt-in bypass-flag guard is on (~/.nexus-hub/guardrails.json key block_git_bypass_flags; override NEXUS_GUARD_GIT_BYPASS=0 or 1 in the hook environment). To turn this mode off, set block_git_bypass_flags to false in that file; the next command is judged by the new value, with no restart. The user has prevented you from doing this." 0
      fi
    fi
    ;;
esac

# --- Decision ---
# No match: the command is safe. Any non-approvable match: block with its message and
# leave a grant unconsumed. Only approvable matches: a one-time grant may allow it.
if [ "${#HIT_MSG[@]}" -eq 0 ]; then
  exit 0
fi
FIRST="${HIT_MSG[0]}"
ALL_OK=1
for i in "${!HIT_OK[@]}"; do
  if [ "${HIT_OK[$i]}" != 1 ]; then
    if [ "$ALL_OK" = 1 ]; then FIRST="${HIT_MSG[$i]}"; fi
    ALL_OK=0
  fi
done
if [ "$ALL_OK" = 1 ] && _nexus_allowed_once; then
  _nexus_msg "ALLOWED ONCE: '$(_nexus_esc "$COMMAND")' was approved by the user for one run. The next dangerous git command is blocked again."
  exit 0
fi
_nexus_msg "$FIRST"
if [ "$ALL_OK" = 1 ] && [ -n "$GRANT_NOTE" ]; then
  _nexus_msg "$GRANT_NOTE"
fi
if [ "$ALL_OK" = 1 ] && [ "$GRANT_HINT" = 1 ]; then
  _nexus_msg "To allow this exact command once: end your closing message with this exact command in a code block and put no text after it. The user's next message can approve it (for example: Approve). A plain deletion of named branches (git branch -D <names>) then stays open for 24 hours, any other command for 15 minutes. While it waits, end every later closing message the same way. Once approved, run this same command first. Do not ask for it in other words or for a different command."
fi
exit 2
