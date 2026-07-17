#!/usr/bin/env bash
# OMNI Worker supervisor — keeps the worker engine alive 24/7.
# Restarts on crash; only exits when Manager orders shutdown (exit 99).
# Run under Termux:Boot on Android, or nohup on PC.
set -u

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
COORD="${COORD:-$HERMES_HOME/omni/coord}"
CODE="${CODE:-$HERMES_HOME/omni/code}"
AGENT_FILE="$HERMES_HOME/omni/agent_id"

# Unique per-device agent id (stable across reboots).
# Prefer OMNI_AGENT_NAME if the operator pinned it (e.g. via scripts/device.sh),
# else fall back to hostname + a short timestamp suffix.
if [ -n "${OMNI_AGENT_NAME:-}" ]; then
  AGENT_ID="$OMNI_AGENT_NAME"
elif [ ! -f "$AGENT_FILE" ]; then
  mkdir -p "$(dirname "$AGENT_FILE")"
  echo "$(hostname)-$(date +%s | tail -c 6)" > "$AGENT_FILE"
fi
AGENT_ID="$(cat "$AGENT_FILE")"
echo "[omni] AGENT_ID=$AGENT_ID COORD=$COORD CODE=$CODE"

# Optional: advertise heavy capability (touch this file on the PC)
# touch "$HERMES_HOME/omni/capability_heavy"

while true; do
  if [ -f "$HERMES_HOME/omni/stop" ]; then
    echo "[omni] stop file present — shutting down"
    rm -f "$HERMES_HOME/omni/stop"
    exit 0
  fi
  cd "$COORD" && git pull -q 2>/dev/null
  python "$COORD/worker.py" "$AGENT_ID" "$COORD" "$CODE" \
    >> "$HERMES_HOME/omni/worker.log" 2>&1
  code=$?
  if [ "$code" -eq 99 ]; then
    echo "[omni] Manager ordered shutdown"; exit 0
  fi
  # backoff then retry -> resilience
  sleep 5
done
