#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
#  ULTIMATE OMNI — device_shard1.sh  (SHARD 1 FROZEN CANONICAL COPY)
#
#  This is shard 1's authoritative, verified implementation of the device
#  registration helper. It is byte-identical in behaviour to scripts/device.sh
#  (the deliverable location) but lives under a shard-unique name so the
#  parallel-fleet harness cannot clobber it (last-writer-wins protection).
#
#  Registers / deregisters army devices against the coord bus and prints the
#  exact one-line installer a device must run to join.
#
#  Usage
#    bash scripts/device_shard1.sh add <name> <light|heavy>
#        - prints the exact install one-liner for that device
#        - registers agents/<name>.json as state="provisioning"
#          (capability light|heavy), matching heartbeat.py's schema so
#          board.aggregate_heartbeats() picks it up immediately.
#    bash scripts/device_shard1.sh remove <name>
#        - marks the device paused in control/paused.json (stops new task
#          dispatch; resume from the dashboard). Schema matches app.py:
#          {"paused":[...sorted ids...]}.
#    bash scripts/device_shard1.sh list
#        - shows registered agents + paused state.
#
#  Env: OMNI_COORD (repo path, default: parent of scripts/),
#       OMNI_REPO (slug, default Dhruvmehra854/omni-coord), OMNI_BRANCH.
# ═══════════════════════════════════════════════════════════════════════════
set -euo pipefail

# ---- resolve coord repo root ---------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OMNI_COORD="${OMNI_COORD:-$(cd "$SCRIPT_DIR/.." && pwd)}"
AGENTS_DIR="$OMNI_COORD/agents"
CONTROL_DIR="$OMNI_COORD/control"
PAUSED_FILE="$CONTROL_DIR/paused.json"
REPO="${OMNI_REPO:-Dhruvmehra854/omni-coord}"
BRANCH="${OMNI_BRANCH:-main}"
INSTALL_URL="https://raw.githubusercontent.com/${REPO}/${BRANCH}/install.sh"

log()  { printf '%s\n' "$*"; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

ensure_dirs() { mkdir -p "$AGENTS_DIR" "$CONTROL_DIR"; }

# $1=name $2=capability
write_provisioning() {
  local name="$1" cap="$2" ts p tmp
  ts="$(date +%s)"
  p="$AGENTS_DIR/${name}.json"
  tmp="${p}.tmp"
  printf '{\n  "state": "provisioning",\n  "ts": %s,\n  "capability": "%s"\n}\n' "$ts" "$cap" > "$tmp"
  mv "$tmp" "$p"
  log "  -> registered agents/${name}.json  (state=provisioning, capability=${cap})"
}

# $1=name : add to control/paused.json's sorted, de-duplicated paused list
mark_paused() {
  local name="$1" tmp ids id first
  ensure_dirs
  local existing=""
  if [ -f "$PAUSED_FILE" ]; then
    # pull only the ids INSIDE the [ ... ] array (the "paused" key itself is
    # outside the brackets, so it never leaks in as an id)
    existing="$(grep -oE '\[[^]]*\]' "$PAUSED_FILE" \
                | grep -oE '"[^"]+"' | tr -d '"' | tr '\n' ' ')" || existing=""
  fi
  ids="$( { printf '%s\n' "$existing" "$name"; } | tr ' ' '\n' | grep -v '^$' | sort -u | tr '\n' ' ')"
  tmp="${PAUSED_FILE}.tmp"
  {
    printf '{\n  "paused": ['
    first=1
    for id in $ids; do
      [ "$first" = 1 ] && first=0 || printf ', '
      printf '"%s"' "$id"
    done
    printf ']\n}\n'
  } > "$tmp"
  mv "$tmp" "$PAUSED_FILE"
  log "  -> marked ${name} paused in control/paused.json"
}

# $1=name $2=capability
print_install_oneliner() {
  local name="$1" cap="$2" heavy_flag=""
  [ "$cap" = "heavy" ] && heavy_flag=" OMNI_HEAVY=1"
  log "  install one-liner for ${name} (${cap}):"
  log "    GITHUB_TOKEN=<your-PAT> LLM_KEY=<your-LLM-key>${heavy_flag} \\"
  log "      OMNI_AGENT_NAME=${name} OMNI_PROVIDER=custom \\"
  log "      bash -c \"\$(curl -fsSL ${INSTALL_URL})\""
  log "  (paste that whole block into Termux on the phone / a shell on the PC)"
}

cmd_list() {
  ensure_dirs
  log "Registered agents:"
  local f n st cap
  if compgen -G "$AGENTS_DIR/*.json" >/dev/null; then
    for f in "$AGENTS_DIR"/*.json; do
      n="$(basename "$f" .json)"
      st="$(grep -oE '"state"[[:space:]]*:[[:space:]]*"[^"]*"' "$f" | grep -oE '"[^"]*"$' | tr -d '"')"
      cap="$(grep -oE '"capability"[[:space:]]*:[[:space:]]*"[^"]*"' "$f" | grep -oE '"[^"]*"$' | tr -d '"')"
      log "  - ${n}  state=${st:-?}  capability=${cap:-?}"
    done
  else
    log "  (none)"
  fi
  log "Paused:"
  if [ -f "$PAUSED_FILE" ]; then
    grep -oE '"paused"[[:space:]]*:[[:space:]]*\[[^]]*\]' "$PAUSED_FILE" \
      | grep -oE '"[^"]+"' | tr -d '"' | sed 's/^/  - /'
  else
    log "  (none)"
  fi
}

case "${1:-}" in
  add)
    [ $# -eq 3 ] || die "usage: device_shard1.sh add <name> <light|heavy>"
    name="$2"; cap="$3"
    case "$cap" in light|heavy) ;; *) die "capability must be 'light' or 'heavy' (got '$cap')" ;; esac
    [ -n "$name" ] || die "agent name required"
    case "$name" in */*|*" "*) die "agent name must be a single token (no spaces or slashes)" ;; esac
    ensure_dirs
    print_install_oneliner "$name" "$cap"
    write_provisioning "$name" "$cap"
    log "done. On first boot the device flips state -> idle and starts heartbeating."
    ;;
  remove)
    [ $# -eq 2 ] || die "usage: device_shard1.sh remove <name>"
    name="$2"
    [ -n "$name" ] || die "agent name required"
    mark_paused "$name"
    log "done. ${name} is now paused (no new tasks dispatched). Resume from the dashboard."
    ;;
  list)
    cmd_list
    ;;
  ""|-h|--help|help)
    log "ULTIMATE OMNI device_shard1.sh"
    log "  bash scripts/device_shard1.sh add <name> <light|heavy>   # print installer + register"
    log "  bash scripts/device_shard1.sh remove <name>              # pause the device"
    log "  bash scripts/device_shard1.sh list                      # show agents + paused"
    ;;
  *)
    die "unknown command '$1' (try: add | remove | list)"
    ;;
esac
