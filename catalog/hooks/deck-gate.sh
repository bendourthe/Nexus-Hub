#!/usr/bin/env bash
# Turn-end slide deck gate - Part of Nexus-Hub (v4.15.25)
#
# Thin adapter over ~/.nexus-hub/scripts/deck_gate.py. Register it on two events:
#   the prompt-submit event  (records the workspace decks once per session)
#   the turn-end event       (blocks once per changed, ungraded deck version)
# The core reads which one from the payload's hook_event_name; "baseline" or
# "stop" as the first argument overrides that.
# The decision logic lives in the installed core, never in the working tree, so a
# repository cannot plant its own version. A session that touched no deck is never
# affected. If Python or the core is missing, this hook allows the event.
# Decision record: docs/decisions/implemented/tooling/2026-12-07-slide-deck-turn-end-gate.md
#
# Runtime controls (checked on EVERY invocation):
#   Disable by name:          export NEXUS_DISABLED_HOOKS=deck-gate
#   Skip non-essential hooks: export NEXUS_HOOK_PROFILE=minimal
set -uo pipefail

_HOOK_NAME="deck-gate"

case ",${NEXUS_DISABLED_HOOKS:-}," in
  *",$_HOOK_NAME,"*) exit 0 ;;
esac
if [ "${NEXUS_HOOK_PROFILE:-}" = "minimal" ]; then
  exit 0
fi

# Optional mode; without it the core infers baseline or stop from the payload's
# hook_event_name (Codex's hook renderer passes no arguments).
_mode="${1:-}"
case "$_mode" in
  ""|baseline|stop) ;;
  *) exit 0 ;;
esac

_core="${HOME}/.nexus-hub/scripts/deck_gate.py"
_python="$(command -v python3 || command -v python || true)"
if [ -z "$_python" ] || [ ! -f "$_core" ]; then
  if [ ! -t 0 ]; then cat >/dev/null 2>&1 || true; fi
  exit 0
fi

# The core stays silent when Cursor runs this copy from an imported .claude/hooks
# registration; Cursor's native registration speaks instead.
NEXUS_DECK_GATE_HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
export NEXUS_DECK_GATE_HOOK_DIR

if [ -n "$_mode" ]; then
  "$_python" "$_core" "$_mode"
else
  "$_python" "$_core"
fi
exit $?
