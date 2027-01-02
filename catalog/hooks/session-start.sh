#!/usr/bin/env bash
# session-start.sh - SessionStart hook for Nexus-Hub
# Injects a brief catalog orientation at the start of every new Claude Code session,
# then (if present) surfaces the project-scoped digest of the previous session
# written by session-summary.sh on Stop / PreCompact / SessionEnd.
#
# Runtime controls:
#   NEXUS_DISABLED_HOOKS=session-start         skip this hook entirely
#   NEXUS_HOOK_PROFILE=minimal                 skip this hook entirely
#   NEXUS_SESSION_DIGEST=off                   skip digest read only
#   NEXUS_SESSION_DIGEST_PATH=<path>           override digest path (project-relative)
#   NEXUS_SESSION_START_MAX_CHARS=<int>        cap digest output (default 8000)
#   NEXUS_WORKTREE_NOTICE=off                  skip the worktree placement notice
#   NEXUS_LANE_NOTICE=off                      skip the idle minor-run lane notice
set -euo pipefail

_HOOK_NAME="session-start"
_DISABLED="${NEXUS_DISABLED_HOOKS:-}"
if [[ ",$_DISABLED," == *",$_HOOK_NAME,"* ]]; then exit 0; fi
if [[ "${NEXUS_HOOK_PROFILE:-full}" == "minimal" ]]; then exit 0; fi

# --- Nexus-Hub source label (v4.14.8) ---
# Every message this hook prints starts with the tag, so a reader can tell a
# Nexus-Hub message from a harness message. The hook name in the tag is the
# NEXUS_DISABLED_HOOKS value. Decision record:
# docs/decisions/implemented/tooling/2026-10-30-hook-messages-name-nexus-hub.md
readonly _NEXUS_TAG="[Nexus-Hub: session-start]"
# Make CR, LF, ESC and the other C0 control characters in an echoed value
# visible, so a file name or command cannot start a forged tagged line.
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
# Print the tag and the message to stdout (SessionStart context the agent
# reads); every further argument is a continuation line printed as is.
_nexus_msg() {
  local line
  printf '%s %s\n' "$_NEXUS_TAG" "$1"
  shift
  for line in "$@"; do printf '%s\n' "$line"; done
}

# --- Resume: waiting git approvals do not carry over (v4.17.4) ---
# A resumed session keeps its id. The payload is read only when a git approval was ever
# recorded; the helper acts only on a resume payload. Fails open and silent.
_grants="${NEXUS_HUB_RUNS_DIR:-${HOME:-${USERPROFILE:-}}/.nexus-hub/runs}/git-grants"
_guard_helper="${HOME:-${USERPROFILE:-}}/.nexus-hub/scripts/git_guard_grant.py"
if [ -d "$_grants" ] && [ -f "$_guard_helper" ] && [ ! -t 0 ]; then
  _payload=""
  IFS= read -r -d '' -t 2 _payload || true
  if [[ "$_payload" == *'"resume"'* ]]; then
    for _py in python3 python; do
      command -v "$_py" >/dev/null 2>&1 || continue
      if printf '%s' "$_payload" | "$_py" -B "$_guard_helper" forget --hook >/dev/null 2>&1; then break; fi
    done
  fi
fi

# Banner: one line, facts read from real files only (v4.13.3). The version is
# printed only when VERSION holds one bounded semver line; any other payload
# (missing, empty, multi-line, over 32 characters) drops the version and never
# echoes the file. Version and index path come from the same resolved home.
HOME_DIR="${NEXUS_HOME:-$HOME/.nexus-hub}"
_version=""
if [ -f "$HOME_DIR/VERSION" ]; then
  _raw=$(head -c 64 "$HOME_DIR/VERSION" 2>/dev/null || true)
  _raw="${_raw%$'\r'}"
  if [[ "$_raw" != *$'\n'* ]] && [ "${#_raw}" -le 32 ] \
     && [[ "$_raw" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.]+)?$ ]]; then
    _version="$_raw"
  fi
fi
if [ -n "$_version" ]; then
  _banner="Nexus-Hub v$_version active; full skill index: $(_nexus_esc "$HOME_DIR")/data/SKILL_INDEX.md"
else
  _banner="Nexus-Hub active; full skill index: $(_nexus_esc "$HOME_DIR")/data/SKILL_INDEX.md"
fi

# Git: one line. The harness already supplies branch and recent commits.
if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  _branch=$(git symbolic-ref --short HEAD 2>/dev/null || echo "detached")
  _changed=$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')
  _git_line="Git: $(_nexus_esc "$_branch"), $_changed changed file(s)"
else
  _git_line="Git: unavailable"
fi
_nexus_msg "$_banner" "$_git_line"
_nexus_msg "Implementation status: use implement-phase/scripts/status_report.py; during a run its verbatim report replaces the Completed / Verified / Open / Next summary and any insight boxes; full at start/resume, new decisions and requests; compact at material checkpoints or after 5 minutes at a reporting boundary; no report on tool narration. Questions: ask every decision through the host's native question tool when it has one, with option A the recommendation labeled (Recommended) and plain-word descriptions, keep background work running, and start no further user-facing action until answered; without one, a plain issue and a table (Option | What happens | Trade-off), A recommended, repeated in every later message until answered. Manual tasks: numbered steps; stop at the first step whose output you need. Waiting on the user: put an 'Action needed' heading (## Action needed) in the message and restate every step or the full decision under it; never write 'from earlier' or 'above', and print any message, prompt, handoff, or commands you name in full. Keep spaced Status, Goals, Decisions and Running headings."

# --- Worktree placement notice (v4.15.6) ---
# Local and read-only: runs the installed `nexus_worktrees.py list` for the
# current repository (git only, no network) and prints one line when a linked
# worktree sits outside <root>/<project> or is prunable. Silent outside a
# repository, when the helper is not installed, on any error, and when clean.
# NEXUS_WORKTREE_NOTICE=off skips it.
if [[ "${NEXUS_WORKTREE_NOTICE:-on}" != "off" ]] && [ -f "$HOME_DIR/scripts/nexus_worktrees.py" ] \
   && command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  _wt_top=$(git rev-parse --show-toplevel 2>/dev/null || true)
  _wt_sum='import json, pathlib, sys
d = json.load(sys.stdin)
w = [x for x in d.get("worktrees", []) if not x.get("main")]
n = sum(1 for x in w if x.get("in_policy") is False)
m = sum(1 for x in w if x.get("prunable"))
if n or m:
    print("Worktrees: %d outside %s, %d prunable. Run the worktree hygiene step (using-git-worktrees)." % (n, pathlib.Path(d.get("root", "")) / d.get("project", ""), m))'
  for _wt_py in python3 python; do
    command -v "$_wt_py" >/dev/null 2>&1 || continue
    _wt_cmd=("$_wt_py" -B "$HOME_DIR/scripts/nexus_worktrees.py" list --repo "$_wt_top" --json)
    if command -v timeout >/dev/null 2>&1; then _wt_cmd=(timeout 10 "${_wt_cmd[@]}"); fi
    _wt_json=$("${_wt_cmd[@]}" 2>/dev/null) || _wt_json=""
    [ -n "$_wt_json" ] || continue
    _wt_line=$(printf '%s' "$_wt_json" | "$_wt_py" -B -c "$_wt_sum" 2>/dev/null || true)
    _wt_line=${_wt_line%$'\r'}
    if [ -n "$_wt_line" ]; then _nexus_msg "$(_nexus_esc "$_wt_line")"; fi
    break
  done
fi
# --- end worktree placement notice ---

# --- Idle minor-run lane notice (v4.15.6) ---
# Local and read-only: when a live minor run record belongs to this repository,
# prints one line naming members with no worker, blocked lanes whose
# prerequisite shipped, and lanes waiting on the user. SessionStart also fires
# after compaction, which is when a coordinator most often forgets to refill
# lanes. Silent when lane_health.py is not installed, on any error, and when no
# member is idle. NEXUS_LANE_NOTICE=off skips it.
if [[ "${NEXUS_LANE_NOTICE:-on}" != "off" ]] && command -v git >/dev/null 2>&1 \
   && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  _ln_script=""
  for _ln_try in "${NEXUS_LANE_HEALTH:-}" \
      "$HOME_DIR/src/catalog/skills/workflow/implement-phase/scripts/lane_health.py" \
      "$HOME/.claude/skills/implement-phase/scripts/lane_health.py"; do
    if [ -n "$_ln_try" ] && [ -f "$_ln_try" ]; then _ln_script=$_ln_try; break; fi
  done
  if [ -n "$_ln_script" ]; then
    _ln_top=$(git rev-parse --show-toplevel 2>/dev/null || true)
    for _ln_py in python3 python; do
      command -v "$_ln_py" >/dev/null 2>&1 || continue
      _ln_cmd=("$_ln_py" -B "$_ln_script" notice --repo "$_ln_top" --runs-dir "$HOME_DIR/runs")
      if command -v timeout >/dev/null 2>&1; then _ln_cmd=(timeout 10 "${_ln_cmd[@]}"); fi
      _ln_line=$("${_ln_cmd[@]}" 2>/dev/null) || _ln_line=""
      _ln_line=${_ln_line%$'\r'}
      if [ -n "$_ln_line" ]; then _nexus_msg "$(_nexus_esc "$_ln_line")"; fi
      break
    done
  fi
fi
# --- end idle minor-run lane notice ---

# --- Environment-fact replay (v4.15.5, opt-in: NEXUS_ENV_FACTS=on) ---
if [[ "${NEXUS_ENV_FACTS:-off}" == "on" ]]; then
  _tl_src="${BASH_SOURCE[0]//\\//}"
  case "$_tl_src" in */*) _tl_dir="${_tl_src%/*}" ;; *) _tl_dir="." ;; esac
  _tl_dir="$(cd "$_tl_dir" 2>/dev/null && { pwd -W 2>/dev/null || pwd; })"
  _tl_helper="$_tl_dir/_turn_ledger.py"
  if [ -n "$_tl_dir" ] && [ -f "$_tl_helper" ]; then
    for _tl_py in python3 python; do
      command -v "$_tl_py" >/dev/null 2>&1 || continue
      if "$_tl_py" "$_tl_helper" rotate >/dev/null 2>&1; then
        _tl_out="$("$_tl_py" "$_tl_helper" facts 2>/dev/null || true)"
        if [ -n "$_tl_out" ]; then
          printf '%s\n' "$_tl_out"  # nexus: hook-msg-exempt helper output carries the session-start tag and heading
        fi
        break
      fi
    done
  fi
fi
# --- end environment-fact replay ---

# --- Surface the last-session digest (memory-persistence subset) ---
if [[ "${NEXUS_SESSION_DIGEST:-on}" == "off" ]]; then
  exit 0
fi

PROJECT_ROOT="$(pwd)"
if command -v git >/dev/null 2>&1; then
  GIT_TOPLEVEL=$(git rev-parse --show-toplevel 2>/dev/null || true)
  if [ -n "$GIT_TOPLEVEL" ]; then
    PROJECT_ROOT="$GIT_TOPLEVEL"
  fi
fi

DIGEST_REL="${NEXUS_SESSION_DIGEST_PATH:-.nexus/context/last-session.md}"
DIGEST_PATH="$PROJECT_ROOT/$DIGEST_REL"

if [ -f "$DIGEST_PATH" ]; then
  MAX_CHARS="${NEXUS_SESSION_START_MAX_CHARS:-8000}"
  # Sanity-check the cap; fall back to default if it isn't a positive integer.
  if ! [[ "$MAX_CHARS" =~ ^[0-9]+$ ]] || [ "$MAX_CHARS" -le 0 ]; then
    MAX_CHARS=8000
  fi
  digest_content=$(head -c "$MAX_CHARS" "$DIGEST_PATH" 2>/dev/null || true)
  if [ -n "$digest_content" ]; then
    # If we truncated, note it so the agent can decide whether to read the full file.
    digest_size=$(wc -c < "$DIGEST_PATH" 2>/dev/null | tr -d ' ' || echo 0)
    _digest_rel=$(_nexus_esc "$DIGEST_REL")
    printf '\n'  # nexus: hook-msg-exempt blank separator before the digest
    if [ -n "$digest_size" ] && [ "$digest_size" -gt "$MAX_CHARS" ]; then
      _nexus_msg "Last session digest ($_digest_rel, capped at $MAX_CHARS chars):" "" "$digest_content" "" \
        "(digest truncated -- read $_digest_rel for the full file)"
    else
      _nexus_msg "Last session digest ($_digest_rel, capped at $MAX_CHARS chars):" "" "$digest_content"
    fi
  fi
fi

exit 0
