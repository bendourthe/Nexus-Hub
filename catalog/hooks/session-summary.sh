#!/usr/bin/env bash
# Session Summary - Stop / PreCompact / SessionEnd Hook for Claude Code
# Part of Nexus-Hub.
#
# Two jobs:
#   1. Append a one-line entry to ~/.claude/session-log.md (existing behavior).
#   2. Persist a compact, project-scoped context digest at
#      `.nexus/context/last-session.md` (relative to the git root, or cwd
#      when not in a repo) so the next SessionStart can read it back.
#
# The digest is the local-only reverse-engineered subset of ECC's
# memory-persistence pattern (legacy migration source: docs/archive/v2/v2.3/plans/adoption-ecc-cybersec-skills.md
# T007). It contains:
#   - Timestamp + project name + duration
#   - One git line: `Git: <branch>, <n> changed file(s)` (v4.13.3; the
#     harness already supplies recent commits, so the digest no longer repeats them)
#   - One plan line from ~/.nexus-hub/scripts/plan_status.py --digest
#     (`Plan: unavailable` when the script or Python is missing)
#   - Files touched during the session (git diff HEAD)
#   - On PreCompact only (v4.16.3): the last request, open tasks and unresolved errors
#     ahead of those lines, through _digest_tiers.py; see that file for the fail-closed rules
#
# Runtime controls:
#   NEXUS_DISABLED_HOOKS=session-summary   skip both jobs
#   NEXUS_HOOK_PROFILE=minimal             skip both jobs
#   NEXUS_SESSION_DIGEST=off               skip digest write only
#   NEXUS_SESSION_DIGEST_PATH=<path>       override digest path (project-relative)
#   NEXUS_SESSION_DIGEST_NOW=<text>        fixed Generated: timestamp (tests only)

# Never fail loudly - always exit 0
trap 'exit 0' ERR

# --- Runtime Controls ---
_HOOK_NAME="session-summary"
_DISABLED="${NEXUS_DISABLED_HOOKS:-}"
if [[ ",$_DISABLED," == *",$_HOOK_NAME,"* ]]; then exit 0; fi
if [[ "${NEXUS_HOOK_PROFILE:-full}" == "minimal" ]]; then exit 0; fi

# The payload is read once: the cleanup below and the digest both use it.
INPUT=$(cat 2>/dev/null || true)

# --- Session end: waiting git approvals end with the session (v4.17.4) ---
# First, because the host gives SessionEnd little time. Fails open and silent; the helper
# acts only on a SessionEnd payload (this hook also runs on Stop and PreCompact).
_grants="${NEXUS_HUB_RUNS_DIR:-${HOME:-${USERPROFILE:-}}/.nexus-hub/runs}/git-grants"
_guard_helper="${HOME:-${USERPROFILE:-}}/.nexus-hub/scripts/git_guard_grant.py"
if [[ "$INPUT" == *'"SessionEnd"'* ]] && [ -d "$_grants" ] && [ -f "$_guard_helper" ]; then
  for _py in python3 python; do
    command -v "$_py" >/dev/null 2>&1 || continue
    if printf '%s' "$INPUT" | "$_py" -B "$_guard_helper" forget --hook >/dev/null 2>&1; then break; fi
  done
fi

LOG_FILE="$HOME/.claude/session-log.md"

# --- Ensure log file exists with headers ---
if [ ! -f "$LOG_FILE" ]; then
  mkdir -p "$HOME/.claude" 2>/dev/null || true
  {
    echo "# Claude Code Session Log"
    echo ""
    echo "| Date | Project | Duration | Files Changed |"
    echo "|------|---------|----------|---------------|"
  } > "$LOG_FILE"
fi

# --- Gather data ---
TIMESTAMP="${NEXUS_SESSION_DIGEST_NOW:-$(date "+%Y-%m-%d %H:%M" 2>/dev/null || echo "unknown")}"
PROJECT_ROOT="$(pwd)"
if command -v git >/dev/null 2>&1; then
  GIT_TOPLEVEL=$(git rev-parse --show-toplevel 2>/dev/null || true)
  if [ -n "$GIT_TOPLEVEL" ]; then PROJECT_ROOT="$GIT_TOPLEVEL"; fi
fi
PROJECT_NAME=$(basename "$PROJECT_ROOT" 2>/dev/null || echo "unknown")

# Try to get duration from stdin JSON
DURATION="N/A"
if [ -n "$INPUT" ] && command -v jq >/dev/null 2>&1; then
  PARSED_DURATION=$(printf '%s' "$INPUT" | jq -r '(.session_duration // .duration // empty) | tostring | gsub("[\r\n|]"; " ") | .[0:64]' 2>/dev/null)
  if [ -n "${PARSED_DURATION:-}" ]; then
    DURATION="$PARSED_DURATION"
  fi
fi

# Count files changed via git, and capture the file list for the digest
FILES_CHANGED="N/A"
CHANGED_FILES=""
if command -v git >/dev/null 2>&1; then
  DIFF_STAT=$(git diff --stat HEAD 2>/dev/null | tail -1)
  if [ -n "$DIFF_STAT" ]; then
    NUM_FILES=$(echo "$DIFF_STAT" | grep -o '[0-9]\+ file' | grep -o '[0-9]\+')
    if [ -n "$NUM_FILES" ]; then
      FILES_CHANGED="$NUM_FILES"
    fi
  else
    FILES_CHANGED="0"
  fi
  CHANGED_FILES=$(git diff --name-only HEAD 2>/dev/null | head -30 || true)
fi

# --- Append entry to global session log ---
echo "| $TIMESTAMP | $PROJECT_NAME | $DURATION | $FILES_CHANGED |" >> "$LOG_FILE"

# --- Write project-scoped context digest ---
if [[ "${NEXUS_SESSION_DIGEST:-on}" == "off" ]]; then
  exit 0
fi

# --- Never write .nexus/ into the home folder or a settings folder (v4.15.28) ---
# One rule, in _project_root.py beside this hook (shared with learning-capture and the
# console-window guard). A folder with .git is always a project. Without Python, only the
# home folder itself is recognized.
_nexus_not_a_project() {
  local root="$1" helper py rc
  [ -e "$root/.git" ] && return 1
  helper="$(dirname "${BASH_SOURCE[0]}")/_project_root.py"
  if [ -f "$helper" ]; then
    for py in python3 python; do
      command -v "$py" >/dev/null 2>&1 || continue
      rc=0
      "$py" "$helper" "$root" >/dev/null 2>&1 || rc=$?
      case $rc in 0) return 1 ;; 1) return 0 ;; esac
    done
  fi
  [ "$(cd "$root" 2>/dev/null && pwd -P)" = "$(cd "${HOME:-/nonexistent}" 2>/dev/null && pwd -P)" ]
}
if _nexus_not_a_project "$PROJECT_ROOT"; then exit 0; fi

DIGEST_REL="${NEXUS_SESSION_DIGEST_PATH:-.nexus/context/last-session.md}"
DIGEST_PATH="$PROJECT_ROOT/$DIGEST_REL"
DIGEST_DIR="$(dirname "$DIGEST_PATH")"

mkdir -p "$DIGEST_DIR" 2>/dev/null || exit 0

GIT_LINE="Git: unavailable"
if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  BRANCH=$(git symbolic-ref --short HEAD 2>/dev/null || echo "detached")
  CHANGED_COUNT=$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')
  GIT_LINE="Git: $BRANCH, $CHANGED_COUNT changed file(s)"
fi

# One plan-state line (v4.13.3 DF-3) from the installed plan_status.py, which reads
# the plan files /implement ticks. The first interpreter that can import sys wins,
# so a Store alias that only opens the Store is skipped, as the .ps1 sibling does.
PLAN_LINE="Plan: unavailable"
PLAN_STATUS="$HOME/.nexus-hub/scripts/plan_status.py"
if [ -f "$PLAN_STATUS" ]; then
  for _py in python3 python; do
    if command -v "$_py" >/dev/null 2>&1 && "$_py" -c "import sys" >/dev/null 2>&1; then
      # UTF-8 mode: Windows Git Bash would otherwise decode through the ANSI code page.
      _plan_out=$(PYTHONUTF8=1 PYTHONIOENCODING=utf-8 "$_py" "$PLAN_STATUS" --digest --root "$PROJECT_ROOT" 2>/dev/null | head -1 | tr -d '\r')
      case "$_plan_out" in Plan:*) PLAN_LINE="$_plan_out" ;; esac
      break
    fi
  done
fi

# The existing sections (tier 4), unchanged.
BODY="$(
  echo "## Git context"
  echo ""
  echo "$GIT_LINE"
  echo ""
  echo "## Plan state"
  echo ""
  echo "$PLAN_LINE"
  if [ -n "$CHANGED_FILES" ]; then
    echo ""
    echo "## Files touched this session"
    echo ""
    echo '```'
    echo "$CHANGED_FILES"
    echo '```'
  fi
)"

# --- Priority tiers on PreCompact only (v4.16.3) ---
# _digest_tiers.py parses the transcript so no shell does. Every failure leaves BODY as
# it is, which is today's digest. The last request is kept only when git confirms the
# digest path is ignored; a missing git, a non-repository or any non-zero exit means
# "not ignored" and the request line is omitted (fail closed).
_nexus_digest_ignored() {
  command -v git >/dev/null 2>&1 || return 1
  git -C "$PROJECT_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 1
  git -C "$PROJECT_ROOT" check-ignore -q -- "$1" >/dev/null 2>&1
}
_nexus_py=""
_nexus_helper="$(dirname "${BASH_SOURCE[0]}")/_digest_tiers.py"
if [ -n "$INPUT" ] && [ -f "$_nexus_helper" ]; then
  for _c in python3 python; do
    if command -v "$_c" >/dev/null 2>&1 && "$_c" -c "import sys" >/dev/null 2>&1; then _nexus_py="$_c"; break; fi
  done
fi
if [ -n "$_nexus_py" ]; then
  _meta=""
  if _meta=$(printf '%s' "$INPUT" | PYTHONUTF8=1 PYTHONIOENCODING=utf-8 "$_nexus_py" "$_nexus_helper" --parse-payload 2>/dev/null); then
    _event=$(printf '%s\n' "$_meta" | sed -n 1p | tr -d '\r')
    _tpath=$(printf '%s\n' "$_meta" | sed -n 2p | tr -d '\r')
    if [ "$_event" = "PreCompact" ] && [ -n "$_tpath" ]; then
      _abs_digest="$(cd "$DIGEST_DIR" 2>/dev/null && pwd -P)/$(basename "$DIGEST_PATH")"
      _notice=""
      if ! _nexus_digest_ignored "$_abs_digest"; then _notice="session tiers omitted: .nexus/ is not git-ignored"; fi
      _max="${NEXUS_SESSION_START_MAX_CHARS:-8000}"
      case "$_max" in ''|*[!0-9]*) _max=8000 ;; esac
      _args=(--transcript "$_tpath" --cap "$((_max > 400 ? _max - 300 : 200))")
      if [ -n "$_notice" ]; then _args+=(--request-notice "$_notice"); fi
      if _out=$(printf '%s' "$BODY" | PYTHONUTF8=1 PYTHONIOENCODING=utf-8 "$_nexus_py" "$_nexus_helper" "${_args[@]}" 2>/dev/null); then
        if [ -n "$_out" ]; then BODY="$_out"; fi
      fi
    fi
  fi
fi

# Use a temp file + atomic rename so a partial write never leaves a corrupt digest.
# umask 077: the digest can hold redacted user text, so it is created owner-only.
TMP_DIGEST="$(umask 077; mktemp "${DIGEST_DIR}/.last-session.XXXXXX" 2>/dev/null || echo "${DIGEST_PATH}.tmp.$$")"
{
  echo "# Last session digest"
  echo ""
  echo "Generated: $TIMESTAMP"
  echo "Project: $PROJECT_NAME"
  echo "Duration: $DURATION"
  echo ""
  printf '%s\n' "$BODY"
} > "$TMP_DIGEST" 2>/dev/null || { rm -f "$TMP_DIGEST" 2>/dev/null; exit 0; }
mv -f "$TMP_DIGEST" "$DIGEST_PATH" 2>/dev/null || true

exit 0
