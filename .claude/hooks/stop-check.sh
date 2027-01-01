#!/usr/bin/env bash
# Claude Code Stop hook: runs scripts/check.sh and exits 2 on failure so the
# agent receives stderr feedback and repairs failing checks before stopping.
#
# Guardrails (per claude.dev/blog/rethinking-claude-code-best-practices):
# - Only runs in cloud sessions (CLAUDE_CODE_REMOTE=true) or when explicitly
#   opted in locally (JARVIS_RUN_STOP_HOOK=1), because hooks run outside the
#   local OS sandbox.
# - Caps consecutive stop blocks at MAX_ATTEMPTS (3) per session to prevent
#   runaway loops on unfixable checks; CI remains the final merge gate.
# - Always writes a non-empty line to stdout on exit 2 so stderr messages
#   containing "no such file" are never misinterpreted as a missing hook script.

set -u

MAX_ATTEMPTS="${JARVIS_STOP_HOOK_MAX_ATTEMPTS:-3}"

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ] && [ "${JARVIS_RUN_STOP_HOOK:-0}" != "1" ]; then
  exit 0
fi

PAYLOAD="$(cat 2>/dev/null || true)"
SESSION_ID="$(printf '%s' "$PAYLOAD" | python3 -c '
import json, re, sys
try:
    data = json.load(sys.stdin)
    sid = str(data.get("session_id") or "default")
except Exception:
    sid = "default"
print(re.sub(r"[^A-Za-z0-9._-]", "_", sid)[:64])
' 2>/dev/null || echo "default")"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COUNTER_FILE="/tmp/jarvis-stop-hook-${SESSION_ID}.count"

ATTEMPTS=0
if [ -f "$COUNTER_FILE" ]; then
  ATTEMPTS="$(cat "$COUNTER_FILE" 2>/dev/null || echo 0)"
fi
if ! [[ "$ATTEMPTS" =~ ^[0-9]+$ ]]; then
  ATTEMPTS=0
fi

OUTPUT="$(bash "$REPO_ROOT/scripts/check.sh" 2>&1)"
STATUS=$?

if [ "$STATUS" -eq 0 ]; then
  rm -f "$COUNTER_FILE"
  exit 0
fi

NEXT_ATTEMPTS=$((ATTEMPTS + 1))
printf '%s\n' "$NEXT_ATTEMPTS" > "$COUNTER_FILE" 2>/dev/null || true

if [ "$NEXT_ATTEMPTS" -gt "$MAX_ATTEMPTS" ]; then
  echo "stop-check: reached ${MAX_ATTEMPTS} consecutive failures; allowing stop (CI will still gate merge)." >&2
  rm -f "$COUNTER_FILE"
  exit 0
fi

# Non-empty stdout prevents false "hook file not found" classification when stderr contains "no such file".
echo "stop-check: failed (attempt ${NEXT_ATTEMPTS}/${MAX_ATTEMPTS})"
{
  echo "scripts/check.sh failed (attempt ${NEXT_ATTEMPTS}/${MAX_ATTEMPTS}). Fix the failures below before finishing:"
  echo ""
  printf '%s\n' "$OUTPUT"
} >&2
exit 2
