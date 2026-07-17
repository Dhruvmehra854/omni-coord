#!/usr/bin/env bash
# =============================================================================
# ULTIMATE OMNI — device.sh : register / deregister army devices from the CLI.
#
# Keeps the coord bus (agents/ + control/paused.json) in sync with the phones
# and PC that join the army, and prints the exact one-line installer a device
# needs to run. This is the human-facing counterpart to the auto-onboarding the
# worker does on first boot.
#
# Usage
#   bash scripts/device.sh add <name> <light|heavy>
#       - prints the exact install one-liner for that device
#       - registers agents/<name>.json as "provisioning" (capability light|heavy)
#   bash scripts/device.sh remove <name>
#       - marks the device paused in control/paused.json (keeps its data; just
#         stops it from being dispatched new work until resumed from the dashboard)
#   bash scripts/device.sh list
#       - shows registered agents + paused state
#
# Env overrides
#   OMNI_COORD   path to the omni-coord clone (default: repo root of this script)
#   OMNI_REPO    github repo slug for the installer URL (default Dhruvmehra854/omni-coord)
#   OMNI_BRANCH  installer branch (default: main)
#
# The agent JSON schema matches heartbeat.py so board.aggregate_heartbeats()
# picks it up: {"state":"provisioning","ts":<epoch>,"capability":"light"|"heavy"}.
# The paused file schema matches dashboard/app.py: {"paused":[...sorted ids...]}.
#
# Pure POSIX/bash — no python / jq dependency, so it runs on Termux, Linux,
# macOS and (git-bash) Windows alike.
# =============================================================================
set -euo pipefail

# ---- resolve the coord repo root ---------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export OMNI_COORD="${OMNI_COORD:-$(cd "$SCRIPT_DIR/.." && pwd)}"

AGENTS_DIR="$OMNI_COORD/agents"
CONTROL_DIR="$OMNI_COORD/control"
PAUSED_FILE="$CONTROL_DIR/paused.json"
REPO="${OMNI_REPO:-Dhruvmehra854/omni-coord}"
BRANCH="${OMNI_BRANCH:-main}"
INSTALL_URL="https://raw.githubusercontent.com/${REPO}/${BRANCH}/install.sh"

# ---- helpers ----------------------------------------------------------------
log()  { printf '%s\n' "$*"; }
die()  { printf 'device.sh: %s\n' "$*" >&2; exit 1; }

ensure_dirs() { mkdir -p "$AGENTS_DIR" "$CONTROL_DIR"; }

# read the paused id list (space separated) from control/paused.json.
# Extracts ONLY the quoted ids inside the [...], never the "paused" key itself.
read_paused() {
  if [ -f "$PAUSED_FILE" ]; then
    grep -oE '"paused"[[:space:]]*:[[:space:]]*\[[^]]*\]' "$PAUSED_FILE" 2>/dev/null \
      | sed -E 's/.*\[//; s/\].*//' \
      | grep -oE '"[^"]+"' | tr -d '"' | tr '\n' ' '
  fi
}

# write control/paused.json with $name guaranteed present, ids sorted + de-duped
write_paused() {  # $1 = name to ensure present
  ensure_dirs
  local cur ids tmp id first=1
  cur="$(read_paused)"
  ids="$( { printf '%s\n' "$cur" "$1"; } | tr ' ' '\n' | grep -v '^$' | sort -u | tr '\n' ' ')"
  tmp="${PAUSED_FILE}.tmp"
  {
    printf '{\n  "paused": ['
    for id in $ids; do
      [ "$first" = 1 ] && first=0 || printf ', '
      printf '"%s"' "$id"
    done
    printf ']\n}\n'
  } > "$tmp"
  mv "$tmp" "$PAUSED_FILE"
}

# register agents/<name>.json as provisioning (atomic tmp+rename)
write_provisioning() {  # $1 = name ; $2 = capability
  local name="$1" cap="$2" ts tmp
  ts="$(date +%s)"
  ensure_dirs
  local p="$AGENTS_DIR/${name}.json"
  tmp="${p}.tmp"
  printf '{\n  "state": "provisioning",\n  "ts": %s,\n  "capability": "%s"\n}\n' "$ts" "$cap" > "$tmp"
  mv "$tmp" "$p"   # atomic replace; this file is owned by this device
  log "  registered agents/${name}.json  (state=provisioning, capability=${cap})"
}

print_install_oneliner() {  # $1 = name ; $2 = capability
  local name="$1" cap="$2" heavy_flag=""
  [ "$cap" = "heavy" ] && heavy_flag=" OMNI_HEAVY=1"
  log "  install one-liner for ${name} (${cap}):"
  log "    GITHUB_TOKEN=<your-PAT> LLM_KEY=<your-LLM-key>${heavy_flag} \\"
  log "      OMNI_AGENT_NAME=${name} OMNI_PROVIDER=custom \\"
  log "      bash -c \"\$(curl -fsSL ${INSTALL_URL})\""
  log "  (paste that entire block into Termux on the phone / a shell on the PC)"
}

cmd_list() {
  ensure_dirs
  log "Registered agents:"
  if [ -d "$AGENTS_DIR" ]; then
    for f in "$AGENTS_DIR"/*.json; do
      [ -e "$f" ] || continue
      local n st cap
      n="$(basename "$f" .json)"
      st="$(grep -oE '"state"[[:space:]]*:[[:space:]]*"[^"]*"' "$f" | grep -oE '"[^"]*$' | tr -d '"')"
      cap="$(grep -oE '"capability"[[:space:]]*:[[:space:]]*"[^"]*"' "$f" | grep -oE '"[^"]*$' | tr -d '"')"
      log "  - ${n}  state=${st:-?}  capability=${cap:-?}"
    done
  fi
  log "Paused:"
  if [ -f "$PAUSED_FILE" ]; then
    read_paused | tr ' ' '\n' | grep -v '^$' | sed 's/^/  - /'
  else
    log "  (none)"
  fi
}

usage() {
  cat <<'EOF'
usage:
  device.sh add <name> <light|heavy>     register a device + print its install line
  device.sh remove <name>                pause a registered device (control/paused.json)
  device.sh list                         show agents + paused state
examples:
  scripts/device.sh add pixel9 light
  scripts/device.sh add homeserver heavy
  scripts/device.sh remove pixel9
EOF
}

# ---- command dispatch -------------------------------------------------------
main() {
  local cmd="${1:-}"; shift || true
  case "$cmd" in
    add)
      [ $# -ge 2 ] || { echo "device.sh add: need <name> <light|heavy>" >&2; usage >&2; exit 2; }
      local name="$1" cap="$2"
      case "$cap" in
        light|heavy) ;;
        *) die "capability must be 'light' or 'heavy' (got '$cap')" ;;
      esac
      case "$name" in
        */*|*" "*|"") die "agent name must be a single token (no spaces or slashes)" ;;
      esac
      print_install_oneliner "$name" "$cap"
      write_provisioning "$name" "$cap"
      log "done. When the device first boots it will flip state -> idle and start heartbeating."
      ;;
    remove)
      [ $# -ge 1 ] || { echo "device.sh remove: need <name>" >&2; usage >&2; exit 2; }
      local name="$1"
      [ -n "$name" ] || die "agent name required"
      write_paused "$name"
      log "done. ${name} is now paused (no new tasks dispatched). Resume from the dashboard."
      ;;
    list)
      cmd_list
      ;;
    ""|-h|--help|help)
      usage
      ;;
    *)
      die "unknown command '$cmd' (try: add | remove | list)"
      ;;
  esac
}

main "$@"
